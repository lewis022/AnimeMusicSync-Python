"""Unattended quarter. Input is the quarter alone. No legacy data or reviews."""
from datetime import date,timedelta
from pathlib import Path
from collections import Counter,defaultdict
import argparse
import hashlib
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from source_collect import ROOT,read,save,urls,fetch,atlas,ranking,anishima,SEASONS,next_period
from source_calendar import ENDPOINT,elements,parse,swap
from source_list import key,base,classify,export,unique_songs,write_csv,overlap

AREA=ROOT/'data/blind'
OUT=ROOT/'reports/blind'

def lock(p):
    folder=AREA/p
    scripts=Path(__file__).parent
    files=['source_blind','source_list','source_calendar','source_collect','source_report','season_rules','credit_hints']
    hashes={x:hashlib.sha256((scripts/(x+'.py')).read_bytes()).hexdigest() for x in files}
    spec=dict(period=p,code=hashes,draft=['atlas','calendar'],holdout=['ranking','anishima'],
              criterion='作品、用途、规范化完整曲名匹配，另报署名一致；原表全部行作分母')
    path=folder/'lock.json'
    if path.exists() and read(path)!=spec:
        raise ValueError('源码变化，不能替换首测')
    if not path.exists():
        save(path,spec)

def retrieve(folder,label,url,parse_body):
    path=folder/(label+'.json')
    stop=folder/(urlsplit(url).hostname+'.stop.json')
    if not path.exists():
        if stop.exists():
            return []
        try:
            rows=parse_body(fetch(url))
            status=200
        except (OSError,ValueError) as exc:
            status=getattr(exc,'code',type(exc).__name__)
            rows=[]
            if status in (429,403,503):
                save(stop,dict(code=status,url=url))
        save(path,dict(url=url,status=status,rows=rows))
        time.sleep(1.4)
    return read(path)['rows']

def chart(folder,p,site):
    u=urls(p)[site]
    def parse_table(body):
        result=list(ranking(body) if site=='ranking' else (atlas if site=='atlas' else anishima)(body,u))
        if not result:
            raise ValueError('no rows')
        return result
    return retrieve(folder,p+'-'+site,u,parse_table)

def quarter(d):
    return str(d//12)+'-'+SEASONS[(d%12)//3]

def window(p):
    year,season=p.split('-')
    return int(year)*12+3*SEASONS.index(season)

def program(folder,p):
    month=window(p)
    start=date(month//12,month%12+1,1)
    end=date((month+3)//12,(month+3)%12+1,1)
    by_id=defaultdict(lambda:defaultdict(set))
    while start<end:
        until=min(end,start+timedelta(days=7))
        span=f'{start:%Y%m%d}_000000-{until:%Y%m%d}_000000'
        url=ENDPOINT+'ProgLookup&Range='+span+'&Fields=TID,Count,Flag,Deleted,StTime,ChID'
        rows=retrieve(folder,'week-'+str(start),url,lambda b:elements(b,'ProgItem'))
        if len(rows)>=5000:
            raise ValueError('truncated')
        for r in rows:
            if r['Deleted']!='0' or int(r['Flag'] or 0)&8 or not r['Count'].isdigit():
                continue
            if str(start)<=r['StTime'][:10]<str(until) and int(r['Count'])>0:
                by_id[r['TID']][r['ChID']].add(int(r['Count']))
        start=until
    return {i:sorted(max(ch.values(),key=lambda seq:(len(seq),max(seq)))) for i,ch in by_id.items()}

def metadata(body):
    for t in elements(body,'TitleItem'):
        info=t.pop('Comment','')
        credits=list(parse(info))
        for block in re.split(r'(?m)^\*',info):
            parts=block.splitlines()
            for line in parts[1:]:
                match=swap(parts[0],line)
                if not match:
                    continue
                main=[x for x in credits if x['role']=='OP' and key(x['title'])==key(match[0])]
                if len(main)==1:
                    credits.append(dict(main[0],role='ED',note=','.join(map(str,sorted(match[1])))))
        yield dict(t,credits=credits)

def canonical(name):
    return re.sub(r'第(\d+)(期|クール)',r'\1\2',key(name))

def scope(folder,p,primary):
    eps=program(folder,p)
    names=retrieve(folder,'names',ENDPOINT+'TitleLookup&TID=*&Fields=TID,Title',lambda b:elements(b,'TitleItem'))
    targets={canonical(t['anime_title_ja']) for t in primary}
    ids=sorted(set(eps)|{x['TID'] for x in names if canonical(x['Title']) in targets},key=int)
    works,raw={},[]
    for n in range(0,len(ids),35):
        url=ENDPOINT+'TitleLookup&TID='+','.join(ids[n:n+35])+'&Fields=TID,Title,Cat,FirstYear,FirstMonth,FirstEndYear,FirstEndMonth,Comment'
        for t in retrieve(folder,'credits-'+str(n),url,lambda b:list(metadata(b))):
            if t['Cat'] not in ('1','10') or not t['FirstYear'] or not t['FirstMonth']:
                continue
            i=t['TID']
            start=int(t['FirstYear'])*12+int(t['FirstMonth'])-1
            end=int(t['FirstEndYear'])*12+int(t['FirstEndMonth'])-1 if t['FirstEndYear'] and t['FirstEndMonth'] else None
            if start>=window(p)+3 or end is not None and end<window(p):
                continue
            owner='normal'
            if end and 4<=end-start<=6:
                owner='full' if quarter(start)==p else 'defer:'+quarter(start)
            def stamp(x):
                return dict(year=x//12,month=x%12+1) if x else dict(year=None,month=None)
            url2='https://cal.syoboi.jp/tid/'+i
            works[i]=dict(work=t['Title'],format='TV/网络',url=url2,start=stamp(start),end=stamp(end),
                          owner=owner,aired=eps.get(i,[]),status='日历署名' if t['credits'] else '未列署名')
            for j,x in enumerate(t['credits']):
                raw.append(dict(x,work=t['Title'],wid=i,url=url2,ref='calendar:'+i+':'+str(j),site='calendar'))
    return works,raw

def link(works,raw,charts,p):
    names=defaultdict(set)
    matches=defaultdict(set)
    for i,x in works.items():
        names[canonical(x['work'])].add(i)
    for t in raw:
        matches[t['role'],key(t['title'])].add(t['wid'])
    rows=[]
    for period,site,items in charts:
        for n,t in enumerate(items):
            name=t['anime_title_ja']
            ids=names[canonical(name)]
            if len(ids)!=1 and len(key(name))>=4:
                ids={i for i in matches[t['role'],key(t['title'])] if key(works[i]['work'])[:4]==key(name)[:4]}
            wid=next(iter(ids)) if len(ids)==1 else ''
            if period!=p and (not wid or works[wid]['owner']!='full'):
                continue
            rows.append(dict(site=site,ref=f'{period}:{site}:{n}',wid=wid,work=name,role=t['role'],
                             title=t['title'],artist=t['artist'],sequence=t['sequence'],url=t['sources'][0],
                             note='、'.join(t.get('usage_notes',[]))))
    return rows+raw

def token(t):
    return t['wid'],t['role'],key(t['title'])

def run(p):
    lock(p)
    f=AREA/p
    primary=chart(f,p,'atlas')
    works,raw=scope(f,p,primary)
    q=next_period(p)
    tables=[(p,'atlas',primary),(q,'atlas',chart(f,q,'atlas'))]
    rules={'check_versions':True}
    draft,_=classify(p,works,link(works,raw,tables,p),rules)
    draft_path=f/'draft.json'
    if draft_path.exists() and read(draft_path)!=draft:
        raise ValueError('首稿变化')
    if not draft_path.exists():
        save(draft_path,draft)
    found=defaultdict(set)
    for t in draft:
        found[token(t)].update(key(a) for a in t['artists'] if a)
    checks=[]
    for site in ('ranking','anishima'):
        holdout=chart(f,p,site)
        tables.append((p,site,holdout))
        for t in link(works,raw,[tables[-1]],p)[:len(holdout)]:
            hit=found.get(token(t),set())
            checks.append([site,t['work'],t['role'],t['title'],t['artist'],int(bool(hit)),int(key(t['artist']) in hit),t['ref']])
    records=link(works,raw,tables,p)
    rows,rejected=classify(p,works,records,rules)
    stats=export(p,works,records,rows,rejected,OUT)
    dest=OUT/p
    checked=read(dest/'evidence.json')
    if checked['uses']!=rows or len(checked['records'])!=len(records):
        raise ValueError('readback')
    write_csv(dest/'holdout.csv',['来源','作品','用途','曲名','歌手','首稿命中','含署名命中','原始行'],checks)
    exceptions={x['ref']:x['reason'] for x in rejected}
    decisions=Counter(exceptions.get(x[-1],'收录') for x in checks)
    report=dict(period=p,draft=len(draft),holdout=len(checks),matched=sum(x[5] for x in checks),
                artist=sum(x[6] for x in checks),disposition=decisions,final=len(rows),songs=stats['unique_queries'],
                single=stats['single_source'],incomplete=stats['incomplete_credits'],
                primary=len(primary),scope=len(works),errors={x.name:read(x).get('status') for x in f.glob('*.json')
                if x.name not in ('lock.json','draft.json') and read(x).get('status')!=200})
    save(dest/'blind.json',report)
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('period',type=lambda p:re.fullmatch(r'\d{4}-(winter|spring|summer|fall)',p)[0])
    print(run(parser.parse_args().period))
