"""Generate conservative cross-spelling candidates from pre-review source rows."""
from functools import lru_cache
import re
from source_probe import key, norm, OLD, read
from source_list import intervals

@lru_cache(None)
def existing(period):
    return [x for x in read(OLD/period/'evidence.json')['records'] if x['site'] in ('calendar','mal','atlas','ranking','anishima')]

def candidate(a,b):
    if a['site']==b['site'] or a['role']!=b['role'] or not a['wid'] or a['wid']!=b['wid']:
        return None
    left,right=key(a['title']),key(b['title'])
    if left==right or not left or not right:
        return None
    for t,k in ((a['title'],right),(b['title'],left)):
        if re.search(r'[一-龯ぁ-んァ-ン]',k) and any(key(t[i+1:-1])==k for i,c in enumerate(t) if c in '（([' and t[-1] in '）)]'):
            return '括号译名'
    if a['artist'] and key(a['artist'])==key(b['artist']):
        if min(len(left),len(right))>=7 and len(left)==len(right) and sum(x!=y for x,y in zip(left,right))==1:
            return '同艺人一字差'
        if key(re.split('[（(]',a['title'])[0])==key(re.split('[（(]',b['title'])[0]) and re.search(r'[（(][ァ-ンー]+[）)]$',a['title']+b['title']):
            return '疑似读音'
    if bool(re.search('[ぁ-龯]',left))!=bool(re.search('[ぁ-龯]',right)):
        x,y=intervals(a['note']),intervals(b['note'])
        if len(x)==len(y)==1 and x[0][0]==y[0][0] and x[0][0]>1 and (x==y or 99999 in (x[0][1],y[0][1])):
            return '集号起点相同'
        n=re.fullmatch(r'(\d+)\([^)]+\)',norm(a['title']).replace(' ',''))
        if n and norm(b['title']).replace(' ','').startswith(n[1]+'('):
            return '同数字和读音格式'

def suggestions(row):
    raw=existing(row['period'])
    pairs=set()
    for a in raw:
        if a['work']!=row['work'] or a['role']!=row['role'] or key(a['title'])!=key(row['title']):
            continue
        for b in raw:
            reason=candidate(a,b)
            if reason:
                pairs.add((reason,b['title'],b['url']))
    return sorted(pairs)
