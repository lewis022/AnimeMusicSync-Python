"""Parse editorial season indexes into work, episode and theme credits."""
import re
from source_probe import HOSTS,collect_one,CACHE,lines,key,read,save

def extract(body):
    page=lines(re.sub('(?i)</(?:h[1-6]|div|td|li)>','\n',body))
    themes=[]
    for i,line in enumerate(page):
        if len(line)>325:
            continue
        m=re.match(r'^(?:第([0-9]+)話)?(OP|ED|オープニング|エンディング)(?:テーマ(?:曲)?|主題歌)?\s*[：:]?\s*(.*)',line)
        if m:
            part=m[3] or ''.join(page[i+1:i+2])
            themes.append(dict(role='OP' if m[2] in ('OP','オープニング') else 'ED',ep=m[1],credit=part[:200],at=i))
    return dict(themes=themes,headings=[(i,x) for i,x in enumerate(page) if re.fullmatch('『.{1,120}』',x)])

def collect(url):
    HOSTS.add('times.abema.tv')
    return collect_one(url,extract,CACHE/'directory'/(url.split('/')[-1]+'.json'))

if __name__=='__main__':
    v=collect('https://times.abema.tv/articles/-/10088308')
    print(v['status'])
    if v['facts']:
        f=v['facts']
        print(len(f['headings']),len(f['themes']),f['headings'][:2], [x for x in f['themes'] if x['ep']][:2])
