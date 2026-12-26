"""Compare automated outputs with a withheld prior review, then publish separate reports."""
import argparse
import csv
from collections import Counter
from source_judge import run, host
from source_probe import OLD, OUT, ROOT, read, save, key, wiki_collect, targets, articles, more_articles
from source_pairs import suggestions
from source_list import export, write_csv
from source_directory import collect


def blind_check(period):
    directory=ROOT/'reports/blind'/period
    ledger=read(directory/'evidence.json')
    pre=read(ROOT/'data/blind'/period/'draft.json')
    summary=read(directory/'blind.json')
    if any(set(x['sites'])-{'calendar','atlas'} for x in pre):
        raise ValueError('保留表进入初稿')
    def ident(x):
        return x['wid'],x['role'],key(x['title'])
    answers={ident(x):{key(s) for s in x['artists']} for x in pre}
    held=[x for x in ledger['records'] if x['site'] in ('ranking','anishima')]
    hits=sum(ident(x) in answers for x in held)
    singers=sum(bool(x['artist']) and key(x['artist']) in answers.get(ident(x),()) for x in held)
    if (len(held),hits,singers)!=(summary['holdout'],summary['matched'],summary['artist']):
        raise ValueError('复算不一致')
    gaps={(t['wid'],t['role'],key(t['title'])) for t in ledger['exceptions'] if t['reason']=='待核歌手'}
    detail=dict(summary,missing_artist_uses=len(gaps),verified=True,coverage='partial')
    save(OUT/(period+'-check.json'),detail)


def publish(rows):
    remaining=[]
    for period in sorted({x['period'] for x in rows}):
        baseline=read(OLD/period/'evidence.json')
        uses=baseline['uses']
        raw=baseline['records']
        for z in rows:
            if z['period']!=period or '单源' not in z['groups']:
                continue
            x,=[x for x in uses if all(x[k]==z[k] for k in ('work','role','title','artist'))]
            if z['verdict']!='用途补证':
                remaining.append([period,x['work'],x['role'],x['title'],x['artist'],z['detail'],z['url']])
                continue
            domain=host(z['proof'])
            if domain in {host(r['url']) for r in raw if r['ref'] in x['refs']}:
                raise ValueError('重复站点')
            ref='probe:'+str(len(raw))
            raw.append(dict(wid=x['wid'],work=x['work'],role=x['role'],sequence=x['sequence'],
                            title=x['title'],artist='',note='',url=z['proof'],site=domain,ref=ref,scope='用途'))
            x['sites'].append(domain)
            x['urls'].append(z['proof'])
            x['refs'].append(ref)
        previous=[x['song'] for x in uses]
        export(period,baseline['works'],raw,uses,baseline['exceptions'],OUT)
        if previous!=[x['song'] for x in uses]:
            raise ValueError('歌曲次序变化')
    write_csv(OUT/'open.csv',['季度','作品','用途','歌曲','歌手','缺口','原出处'],remaining)


def evaluate():
    results=read(OUT/'audit.json')
    counts=Counter()
    proof=Counter()
    comparison=[]
    with (OLD/'review.csv').open(encoding='utf-8-sig') as f:
        old={tuple(x[i] for i in [0,2,3,4,5]):x[6] for x in list(csv.reader(f))[1:] if x[7]=='人工选证'}
    for t in results:
        if '人工' not in t['groups']:
            continue
        k=tuple(t[x] for x in ['period','work','role','title','artist'])
        pairs=suggestions(t)
        decision='异名候选' if pairs else t['verdict']
        counts[decision]+=1
        if decision=='用途补证':
            proof[t['method']]+=1
        comparison.append([*k,decision,'、'.join(sorted({r[1] for r in pairs})),pairs[0][0] if pairs else t['detail'],
                           pairs[0][2] if pairs else t['proof'],old[k]])
    write_csv(OUT/'compare.csv',['季度','作品','用途','歌名','演唱','程序判定','同曲候选','依据','来源','旧结论（仅对照）'],comparison)
    totals=dict(prior=counts,prior_proof=proof,single=Counter(t['verdict'] for t in results if '单源' in t['groups']),
                matched_pairs=sum(x[5]=='异名候选' and x[-1]=='合并' for x in comparison))
    save(OUT/'benchmark.json',totals)
    print(totals)
    publish(results)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--collect',action='store_true')
    args=parser.parse_args()
    if args.collect:
        wiki_collect(targets())
        articles()
        more_articles()
        for ident in ('10088308','10025486','10126305'):
            collect('https://times.abema.tv/articles/-/'+ident)
    run()
    evaluate()
    blind_check('2021-spring')
