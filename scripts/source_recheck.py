"""Offline recheck with optional, rate-limited metadata collection."""
from urllib.parse import quote, urlsplit
import argparse
from collections import Counter
import re
import html
import time
from source_collect import FOLDER, ROOT, HOSTS, fetch, read, save
from source_list import key, load, classify, export, write_csv, base, unique_songs
from source_accept import validate
from source_calendar import elements, ENDPOINT, swap

WINTERS = ('2024-winter','2025-winter')
CACHE = FOLDER/'review'
HOSTS.add('ja.wikipedia.org')

def lines(body):
    body=re.sub(r'(?is)<(style|script|sup)\b[^>]*>.*?</\1>', '',body)
    body=re.sub(r'(?i)</(?:li|dd|dt|tr|p|h[1-6])>|<br[^>]*>', '\n',body)
    return [' '.join(v.split()) for v in html.unescape(re.sub('<[^>]*>','',body)).splitlines() if v.strip()]

def wiki(rows):
    path=CACHE/'wiki.json'
    cache=read(path) if path.exists() else {}
    for name in sorted(set(r['work'] for r in rows)):
        if name in cache:
            continue
        url='https://ja.wikipedia.org/wiki/'+quote(name.replace(' ','_'))
        try:
            page=lines(fetch(url))
        except OSError as e:
            code=getattr(e,'code',0)
            print(name,code,flush=True)
            if code in (403,429,503):
                break
            cache[name]=dict(url=url,status=code,hits=[])
        else:
            hits=[]
            for i,line in enumerate(page[:-1]):
                if re.match(r'(?:オープニング|エンディング)?「[^」]+」',line):
                    description=page[i+1].split('。')[0]
                    if re.search('エンディング|オープニング|主題歌|EDテーマ|OPテーマ',line+description):
                        hits.extend([line[:160],description[:160]])
            cache[name]=dict(url=url,status=200,hits=hits)
        save(path,cache)
        time.sleep(1.5)

def pending():
    return [x for p in WINTERS for x in read(FOLDER/p/'single-first.json')]

def notes(period):
    folder=FOLDER/period
    ids=sorted(read(folder/'calendar.json'))
    dest=folder/'usage-notes.json'
    out=read(dest) if dest.exists() else {}
    todo=[t for t in ids if t not in out]
    for n in range(0,len(todo),50):
        for t in elements(fetch(ENDPOINT+'TitleLookup&TID='+','.join(todo[n:n+50])+'&Fields=TID,Comment'),'TitleItem'):
            out[t['TID']]=[]
            for block in re.split(r'(?m)^\*',t['Comment']):
                if not re.match('オープニング|エンディング|主題歌',block):
                    continue
                for line in block.splitlines()[1:]:
                    if line.startswith('-') and re.search('オープニング|エンディング|OP|ED',line):
                        out[t['TID']].append([block.splitlines()[0],line])
        save(dest,out)
        time.sleep(2)

def calendar_matches(folder,rows):
    lookup=read(folder/'calendar-map.json')
    path=folder/'usage-notes.json'
    notes=read(path) if path.exists() else {}
    out={}
    for i,r in enumerate(rows):
        tid=lookup.get(r['wid'])
        if not tid or r['role']!='ED' or 'calendar' in r.get('sites',[]):
            continue
        found=set()
        for header,line in notes.get(tid,[]):
            pair=swap(header,line)
            if pair and key(pair[0])==key(r['title']):
                found.update(pair[1])
        expected={int(e) for n in r.get('episodes',[]) if re.fullmatch(r'mal [\d, ]+',n)
                  for e in re.findall(r'\d+',n)}
        if expected and found&expected:
            out[i]=dict(kind='用途补证' if expected<=found else '部分补证',
                        detail='日历明确改作 ED 的集数 '+str(sorted(found&expected)),
                        url='https://cal.syoboi.jp/tid/'+tid)
    return out

def album_match(row,album):
    if row['wid']!='172966' or key(row['title']) not in {key(t) for t in album['titles']}:
        return None
    matches={x['artist'] for x in album['tracks'] if key(x['title'])==key(row['title']) and x['artist']}
    if len(matches)==1 and not row['artist']:
        return dict(kind='补歌手',artist=next(iter(matches)),url=album['url'],detail='发行曲目完整版本名唯一匹配，分集用途来自官网')
    return dict(kind='部分补证',url=album['release'],detail='发行清单确认版本名，分集用途仅见官网')

def wiki_match(row,page):
    if page.get('status')!=200:
        return None
    hits=page['hits']
    for j,line in enumerate(hits):
        m=re.match('(?:オープニング|エンディング)?「([^」]+)」',line)
        if not m or key(m[1])!=key(row['title']):
            continue
        info=''.join(hits[j+1:j+2])
        role='オープニング' if row['role']=='OP' else 'エンディング'
        exact=role in line or (not info.startswith('「') and role in info and 'なし' not in info)
        return dict(kind='用途补证' if exact else '部分补证',url=page['url'],
                    detail='同作品、同名、同用途，集数及歌手另计' if exact else '仅找到同名曲，未确认该用途')
    return None

OUT=ROOT/'reports/recheck'

def instrumental(row,aired,pages,credits):
    for c in credits:
        if row['artist'] or any(row[k]!=c[k] for k in ('wid','role','title')):
            continue
        source=pages.get(c['page'],{})
        hits=source.get('hits',[])
        if (any('「'+c['title']+'」' in h and f"第{c['start']}話" in h and f"第{c['end']}話" in h for h in hits)
                and any(c['composer'] in h and 'フルオーケストラ' in h for h in hits)
                and any(c['start']<=e<=c['end'] for e in aired)):
            return dict(kind='器乐候选',url=source['url'],
                        detail=f"第{c['start']}–{c['end']}集，全管弦乐，{c['composer']}为作曲，无人声署名；按器乐单列")


def recheck(period):
    folder=FOLDER/period
    baseline=read(folder/'single-first.json')
    fixes=read(folder/'review.json') if (folder/'review.json').exists() else dict(matches={},aliases={},remove={},extra=[])
    album=read(CACHE/'album.json')
    pages=read(CACHE/'wiki.json')
    orchestra=read(CACHE/'orchestral.json')
    cal=calendar_matches(folder,baseline)
    works,raw,rules=load(period)
    rules.setdefault('titles',{}).update(fixes['aliases'])
    rules.setdefault('decisions',{}).update(fixes['remove'])
    rules.setdefault('display',{}).update(fixes.get('display',{}))
    links=[]
    added=list(fixes['extra'])
    for x in added:
        rules['decisions']['|'.join((x['wid'],x['role'],base(x['title'])))]=dict(reason='',url=x['url'])
    for i,r in enumerate(baseline):
        page=pages.get(r['work'],{})
        proof=fixes['matches'].get(str(i))
        if proof and any(proof[k]!=r[k] for k in ('wid','title','role')):
            raise ValueError('冻结记录变动')
        method='人工选证'
        if not proof:
            method='自动'
            proof=cal.get(i) or album_match(r,album) or wiki_match(r,page)
        if not r['artist']:
            proof=instrumental(r,works[r['wid']]['aired'],pages,orchestra) or proof
        if not proof:
            proof=dict(kind='待核',detail='日历与百科未取得同版本用途证明，页面状态 '+str(page.get('status','无')),url=page.get('url',''))
        refs=r.get('refs') or [r['ref']]
        prior={urlsplit(t['url']).hostname for t in raw if t['ref'] in refs}
        if proof['kind']=='用途补证' and urlsplit(proof['url']).hostname in prior:
            proof=dict(proof,kind='部分补证',detail='与原出处同站，未独立确认用途')
        kind=proof['kind']
        if kind=='器乐候选':
            rules['decisions']['|'.join((r['wid'],r['role'],base(r['title'])))]=dict(reason=proof['detail'],url=proof['url'])
        if kind in ('用途补证','补歌手'):
            original=next(x for x in raw if x['ref']==(r['refs'][0] if 'refs' in r else r['ref']))
            if r['title']!=original['title']:
                rules['titles'][r['wid']+'|'+original['title']]=r['title']
            site='calendar' if i in cal else ('wiki' if 'wikipedia.org/' in proof['url'] else 'press')
            added.append(dict(wid=r['wid'],role=r['role'],title=r['title'],sequence=r['sequence'],
                              artist=proof.get('artist',''),note=r.get('note',''),site=site,url=proof['url']))
            if r['wid']=='139518':
                added[-1]['note']=str(1 if i==34 else 20)
        links.append([period,i+1,r['work'],r['role'],r['title'],proof.get('artist',r['artist']),kind,method,
                      proof['detail'],r.get('url') or r['urls'][0],proof['url']])
    for n,t in enumerate(added):
        raw.insert(n,dict(t,work=works[t['wid']]['work'],ref='review:'+str(n)))
    accepted,exceptions=classify(period,works,raw,rules)
    for item in raw:
        if item['ref'].startswith('review:') and not any(item['ref'] in x['refs'] for x in accepted):
            raise ValueError('补证未归组 '+item['title'])
    result=export(period,works,raw,accepted,exceptions,OUT)
    validate(period,(works,raw,rules),OUT)
    print(period,Counter(x[6] for x in links),result['unique_queries'],result['usage_rows'],result['multi_source'])
    return links

def prepare(period, collect=False):
    folder=FOLDER/period
    if collect:
        notes(period)
    w,raw,rules=load(period)
    uses,exceptions=classify(period,w,raw,rules)
    unique_songs(uses)
    current=[x for x in uses if len(x['sites'])==1]+[x for x in exceptions if x['reason']=='待核歌手']
    path=folder/'single-first.json'
    if not path.exists():
        save(path,current)
    elif read(path)!=current:
        raise ValueError('原始待核清单已变化，请保留原快照并另建版本')
    if collect:
        wiki(current)


def run(periods=WINTERS,collect=False):
    for period in periods:
        if not re.fullmatch(r'[0-9]{4}-(winter|spring|summer|fall)',period):
            raise ValueError(period)
        prepare(period,collect)
    rows=[row for period in periods for row in recheck(period)]
    if tuple(periods)!=WINTERS:
        for period in periods:
            write_csv(OUT/period/'review.csv',['季度','原编号','作品','用途','歌曲','歌手','结论','证据选择','说明','原出处','补查页面'],[x for x in rows if x[0]==period])
        return
    write_csv(OUT/'review.csv',['季度','原编号','作品','用途','歌曲','歌手','结论','证据选择','说明','原出处','补查页面'],rows)
    save(OUT/'summary.json',dict(count=len(rows),kinds=Counter(x[6] for x in rows),methods=Counter(x[7] for x in rows)))

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('periods',nargs='*')
    parser.add_argument('--collect',action='store_true')
    args=parser.parse_args()
    run(args.periods or WINTERS,args.collect)
