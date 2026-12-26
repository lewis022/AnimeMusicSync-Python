"""Collect public metadata only. No search engine, user account or model."""
import csv
import html
import re
import time
import unicodedata
from urllib.parse import quote,urlsplit
from urllib.error import HTTPError
from source_collect import ROOT,read,save,fetch,HOSTS
from source_list import key
from source_recheck import lines

CACHE=ROOT/'data/probe'
OUT=ROOT/'reports/probe'
OLD=ROOT/'reports/recheck'

def norm(x):
    return unicodedata.normalize('NFKC',x).casefold()

def targets():
    items={}
    for file,kind in [('review','人工'),('single','单源')]:
        with (OLD/(file+'.csv')).open(encoding='utf-8-sig') as stream:
            for x in list(csv.reader(stream))[1:]:
                if kind=='人工':
                    if x[7]!='人工选证':
                        continue
                    p,num,work,role,title,artist=x[:6]
                    old=read(ROOT/'data/sources'/p/'single-first.json')[int(num)-1]
                    ep=' / '.join(old.get('episodes',[]))
                    url=x[9]
                else:
                    p,work,role,title,artist,ep,url=x
                uid=(p,work,role,title,ep)
                row=items.setdefault(uid,dict(period=p,work=work,role=role,title=title,artist=artist,
                                             episodes=ep,url=url,groups=[]))
                row['groups'].append(kind)
    return list(items.values())

def collect_one(url,parse,path):
    host=urlsplit(url).hostname
    if path.exists():
        return read(path)
    stop=CACHE/'stop'/(host+'.json')
    if stop.exists():
        return dict(url=url,status='stopped',facts=[])
    try:
        try:
            body=fetch(url)
        except UnicodeDecodeError as exc:
            # Legacy Japanese broadcasters use Windows-31J. Decode the existing bytes.
            body=exc.object.decode('cp932',errors='replace')
    except OSError as e:
        status=getattr(e,'code',0)
        if status in (429,403,503):
            save(stop,dict(url=url,status=status))
        record=dict(url=url,status=status,facts=[])
    else:
        record=dict(url=url,status=200,facts=parse(body))
    save(path,record)
    time.sleep(1.3)
    return record

def wiki_names(work):
    first=unicodedata.normalize('NFKC',work)
    short=re.split(r'(?i)\s+(?:第?\d+期|season\s*\d+|第二幕|弐ノ巻|\(TV\)|[0-9]+nd Season|新章|完璧超人始祖編|続編)',first)[0]
    more=[work.replace('～','〜'),re.split(' [～〜~]',work)[0]]
    if re.search(r' \(\d{4}\)$',work):
        more+=[work[:-1]+'年のテレビアニメ)',work[:-1]+'年のアニメ)',work[:-7]]
    if re.search(r'[ァ-ヴ]!',first):
        more.append(first.replace('!', '！'))
    return list(dict.fromkeys([work,first,short,short+' (アニメ)',*more,short+' (テレビアニメ)']))

def facts(body):
    """Keep credit metadata for each title, never whole articles."""
    page=lines(body)
    result=[]
    section=''
    for i,line in enumerate(page):
        if re.fullmatch(r'(?:テレビアニメ|OVA|ゲーム|主題歌|オープニングテーマ|エンディングテーマ|挿入歌|劇場版|Webアニメ)',line):
            section=line
        m=re.search(r'[「『]([^」』]{1,130})[」』]',line)
        if not m or len(line)>215 or line.startswith(('↑','http')):
            continue
        desc=[line]
        for part in page[i+1:i+4]:
            if part.startswith(('「','『','↑','[編集]')) or len(part)>250:
                break
            if re.search('主題歌|オープニング|エンディング|挿入歌|劇中歌|歌[：:]|による|歌唱',part):
                desc.append(part)
        info=' '.join(desc)
        if not re.search('オープニング|エンディング|挿入歌|主題歌|劇中歌|OPテーマ|EDテーマ',section+' '+info):
            continue
        result.append(dict(title=m[1],section=section,credit=info[:390]))
    return result

def wiki_path(name):
    import hashlib
    return CACHE/'wiki'/(hashlib.sha256(name.encode()).hexdigest()+'.json')

def wiki_collect(rows):
    HOSTS.add('ja.wikipedia.org')
    for work in sorted({x['work'] for x in rows}):
        for name in wiki_names(work):
            url='https://ja.wikipedia.org/wiki/'+quote(name.replace(' ','_'))
            page=collect_one(url,facts,wiki_path(name))
            if page['status']=='stopped':
                return
            if page['facts'] and any(key(f['title'])==key(t['title']) for f in page['facts'] for t in rows if t['work']==work):
                break

if __name__=='__main__':
    rows=targets()
    print(len(rows),flush=True)
    wiki_collect(rows)

# These are previously cited publisher domains, never trusted as proof by themselves.
PUBLISHERS=set('yuiko-ohara.com www.hanakappa.jp mezamashi.media www.openingpedia.com www.shopro.co.jp www.tv-asahi.co.jp kin29man-anime.com www.tv-tokyo.co.jp mitsuhub.com www.imdb.com columbia.jp www.hanatan.love prtimes.jp animemusicranking.com harimaware-koinu-anime.com www.fujitv.co.jp www.ketsume.com www.shinkalion.com db.musictrend.jp aq-moe.com supergenius-entertainment.com'.split())

def article_path(url):
    return CACHE/'article'/wiki_path(url).name

def publisher_facts(body):
    result=[]
    page=lines(body)
    for j,line in enumerate(page):
        if '歌詞' in line or len(line)>420 or not re.search(r'エンディング|オープニング|挿入歌|主題歌|\b(?:OP|ED|Ending|Opening)\b',line,re.I):
            continue
        result.append(dict(label=line,near=[v for v in page[max(0,j-2):j+3] if len(v)<155 and '歌詞' not in v]))
    return result[:80]

def prior_urls():
    with (OLD/'review.csv').open(encoding='utf-8-sig') as stream:
        return {(x[0],x[2],x[3],x[4],x[5]):x[10] for x in list(csv.reader(stream))[1:] if x[7]=='人工选证'}

def articles():
    HOSTS.update(PUBLISHERS)
    for url in sorted(set(prior_urls().values())):
        if urlsplit(url).netloc in PUBLISHERS:
            collect_one(url,publisher_facts,article_path(url))

# Public text articles selected in this investigation, separate from independent discovery.
ADDED={
    '「1分間だけ挿れてもいいよ…」シェアハウスの秘密ルール。':'https://ipufure.af-original.com/news/621/',
    '最強王図鑑 ～The Ultimate Battles～':'https://www.tvguide.or.jp/db/anime/saikyooh/season1/',
    'ドラえもん (2005)':'https://hanaballoon.com/dorachan/data/anime/mizuta/list/data/202401.html',
    'サザエさん':'https://www.fujitv.co.jp/muscat/20170146.html',
    'ぼのぼの (2016)':'https://japan-anime-song.com/bonobono-anison/',
    'はなかっぱ':'https://www.yamauchikeisuke.com/posts/news/owyxtv',
    '悶えてよ、アダムくん':'https://adamkun.af-original.com/news/381/',
    'マッドトイチャッティ':'https://barks.jp/news/940874/',
    'BanG Dream! Morfonication':'https://bushiroad-music.com/musics/brmm-10561/',
    'ちびまる子ちゃん':'https://www.chibimaru.tv/news/entry/2019/006294.html',
}
def more_articles():
    for work,url in ADDED.items():
        if urlsplit(url).hostname not in ('ipufure.af-original.com','www.yamauchikeisuke.com','www.tvguide.or.jp','hanaballoon.com','www.fujitv.co.jp','japan-anime-song.com','www.production-ig.co.jp','adamkun.af-original.com','barks.jp','www.chibimaru.tv','bushiroad-music.com'):
            continue
        HOSTS.add(urlsplit(url).hostname)
        collect_one(url,publisher_facts,article_path(url))
