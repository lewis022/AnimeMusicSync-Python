"""Use fresh metadata without reading earlier conclusions or alias decisions."""
import re
from collections import Counter
from urllib.parse import urlsplit
from source_probe import (CACHE, OUT, OLD, ADDED, key, norm, read, save, targets,
                          wiki_names, wiki_path, article_path, prior_urls)
from source_list import write_csv

ROLE={'OP':r'オープニング|(?<![a-z])op(?![a-z])|\bopening\b',
      'ED':r'エンディング|(?<![a-z])ed(?![a-z])|\bending\b'}

def role_match(role,s):
    return bool(re.search(ROLE[role],norm(s)))

def wiki_judge(row,fact):
    if key(row['title'])!=key(fact['title']):
        return None
    section,credit=fact['section'],fact['credit']
    credit=re.split(r' (?=(?:オープニング|エンディング)(?:テーマ)?「)',credit)[0].removesuffix(' 挿入歌')
    artist=key(row['artist']) in key(credit)
    role=row['role']
    if re.search('OVA|劇場版|ゲーム版|実写版',credit):
        return '范围冲突','同名曲另见其他载体，暂不认定电视用途'
    if ('劇中歌' in credit or '挿入歌' in credit) and role_match('ED' if role=='OP' else 'OP',credit) and not role_match(role,credit):
        return '同名线索','另集出现，不能证明指定集次'
    if ('劇中歌' in credit or '挿入歌' in credit) and ('というてい' in credit or not role_match(role,credit)):
        return '范围冲突','标注插曲，须另核是否兼任片头片尾'
    if not re.match(r'^(?:オープニング|エンディング)?(?:テーマ|主題歌)?[：:]?[「『]',credit):
        return '同名线索','正文提及，缺乏明确署名结构'
    alt='ED' if role=='OP' else 'OP'
    if role_match(alt,credit) and not re.search('入れ替|として使用|に使用|として使われ',credit):
        return '同名线索','常规用途不同，不推断特殊集次'
    if role_match(role,credit) or (role_match(role,section) and not role_match(alt,credit)):
        if re.search('テーマなし|としては使用され',credit):
            return '同名线索','存在否定描述'
        if re.search(r'第\d+話',credit) and re.search(r'第\d+期',credit) and not artist:
            return '同名线索','多季同名，未核到演唱组合'
        if artist or re.search(r'第\d+話|\d+話では',credit):
            return '用途补证','作品、完整曲名及用途匹配，'+('署名吻合' if artist else '有集次说明，歌手另核')
    return '同名线索','仅找到同名曲或笼统主题曲标记'

def directory(row,page):
    index=page['facts']
    if not index:
        return
    for fact in index['themes']:
        heads=[s for n,s in index['headings'] if n<fact['at']]
        if not heads or key(heads[-1])!=key(row['work']) or fact['role']!=row['role']:
            continue
        title=re.fullmatch('(.+?)[「『](.+)[」』]',fact['credit'])
        if not title or key(title[2])!=key(row['title']) or key(title[1])!=key(row['artist']):
            continue
        if fact['ep'] and not re.search(r'(?<!\d)'+fact['ep']+r'(?!\d)',row['episodes']):
            continue
        yield '用途补证','季表精确匹配作品、用途、曲名、演唱'+('及第'+fact['ep']+'集' if fact['ep'] else '')

def article(row,page):
    title=key(row['title'])
    if len(title)<3:
        return
    for v in page['facts']:
        label=v['label']
        if not role_match(row['role'],label):
            continue
        if key(row['title'])==key(row['work']) and '「'+row['title']+'」' not in label:
            continue
        if title in key(label) and not role_match('ED' if row['role']=='OP' else 'OP',label):
            yield '用途补证','指定文章同一句含曲名及用途'
        elif (len(label)<40 and label in v['near'] and
              any(title==key(k) or any(key(s)==title for s in re.findall('[「『]([^」』]+)[」』]',k)) for k in v['near'][v['near'].index(label)+1:])):
            yield '用途补证','指定文章用途标题旁有完整曲名'
        elif any(title in key(k) for k in v['near']):
            yield '同名线索','邻近文字提及曲名，未确认栏目边界'

def host(url):
    return (urlsplit(url).hostname or '').removeprefix('www.')

def judge(row,prior,directories):
    candidates=[]
    visits=[]
    def add(page,route,result):
        if result and host(page['url'])!=host(row['url']):
            candidates.append((*result,route,page['url']))
    for page in directories:
        if row['period']!=page['period']:
            continue
        visits.append(page['url'])
        for hit in directory(row,page):
            add(page,'季度目录',hit)
    for name in wiki_names(row['work']):
        f=wiki_path(name)
        if not f.exists():
            continue
        page=read(f)
        visits.append(page['url'])
        for fact in page['facts']:
            add(page,'自动定位',wiki_judge(row,fact))
    k=tuple(row[n] for n in ['period','work','role','title','artist'])
    for route,url in [('上轮网址',prior.get(k)),('新增网址',ADDED.get(row['work']))]:
        if not url:
            continue
        path=article_path(url)
        if not path.exists():
            continue
        page=read(path)
        visits.append(page['url'])
        for result in article(row,page):
            add(page,route,result)
    rank=['用途补证','范围冲突','同名线索','待核']
    best=min(candidates,key=lambda x:rank.index(x[0]),default=('待核','页面缺失或无足够证据','无',''))
    return dict(row,verdict=best[0],detail=best[1],method=best[2],proof=best[3],
                checked=list(dict.fromkeys(visits)),alternatives=candidates)

def run():
    prior=prior_urls()
    pages=[dict(read(CACHE/'directory'/(i+'.json')),period=p) for i,p in
           [('10088308','2024-winter'),('10025486','2022-summer'),('10126305','2025-winter')]]
    results=[judge(row,prior,pages) for row in targets()]
    save(OUT/'audit.json',results)
    totals={}
    for label,name,size in [('人工','prior',59),('单源','single',49)]:
        rows=[t for t in results if label in t['groups']]
        if len(rows)!=size or not all(t['checked'] for t in rows):
            raise ValueError('漏查')
        totals[name]=dict(count=len(rows),verdict=Counter(x['verdict'] for x in rows),
                          sources=Counter(x['method'] for x in rows if x['verdict']=='用途补证'))
        write_csv(OUT/(name+'.csv'),['季度','动画','用途','歌曲','演唱','集数','判定','方式','说明','原出处','新证据','查阅页数'],
                  ([t[k] for k in ('period','work','role','title','artist','episodes','verdict','method','detail','url','proof')]+[len(t['checked'])] for t in rows))
    print(totals)
    save(OUT/'summary.json',totals)

if __name__=='__main__':
    run()
