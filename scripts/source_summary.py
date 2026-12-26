"""Cross-quarter reconciliation from local, validated reports only."""
from collections import Counter
from source_recheck import OUT, WINTERS, FOLDER, read, save, write_csv
from source_list import key


def main():
    p='2022-summer'
    original=read(FOLDER/p/'cold.json')
    after=read(OUT/p/'evidence.json')
    def positions(data):
        return {(x['wid'],x['role'],key(x['title'])):x for x in data['uses']}
    before,final=positions(original),positions(after)
    assert len(before)==len(original['uses']) and len(final)==len(after['uses'])
    delta=[]
    for label,rows,other in [('新增或改名',final,before),('移出或改名',before,final)]:
        for k,x in rows.items():
            if k not in other:
                delta.append([label,x['work'],x['role'],x['title'],x['artist'],x['urls'][0]])
    write_csv(OUT/p/'delta.csv',['变化','作品','用途','歌名','歌手','出处'],delta)
    raw=read(FOLDER/p/'scope-themes.json')
    stats=dict(initial=len(before),final=len(final),common=len(before.keys() & final.keys()),
               changed=Counter(x[0] for x in delta),credit_status=Counter(x['status'] for x in raw.values()),
               ongoing_limit=read(FOLDER/p/'schedule-stop.json'))
    save(OUT/p/'comparison.json',stats)
    singles=[]
    for period in (*WINTERS,p):
        data=read(OUT/period/'evidence.json')
        for x in data['uses']:
            if len(x['sites'])==1:
                singles.append([period,x['work'],x['role'],x['title'],x['artist'],' / '.join(x['episodes']),x['urls'][0]])
    write_csv(OUT/'single.csv',['季度','作品','用途','歌名','歌手','分集','出处'],singles)
    print(stats)


if __name__=='__main__':
    main()
