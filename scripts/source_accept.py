"""Check exports against independent source rows without network access."""
import csv
from collections import Counter
from source_list import FOLDER, OUT, SITES, load, classify, base, key, read, save, unique_songs


def validate(period, inputs=None, output=OUT):
    w, raw, rules = inputs or load(period)
    path = output / period
    actual = read(path/"evidence.json")
    stats = read(path/"validation.json")
    uses = actual["uses"]
    expected, excluded = classify(period,w,raw,rules)
    unique_songs(expected)
    if expected != uses or excluded != actual["exceptions"]:
        raise ValueError("复算结果不一致")
    songs = read(path/"songs.json")["songs"]
    if actual["records"] != raw or actual["works"] != w:
        raise ValueError("证据或范围已变")
    with (path/"songs.csv").open(encoding="utf-8-sig",newline="") as src:
        table = list(csv.reader(src))[1:]
    if len(songs)!=len(table) or len(uses)!=stats["usage_rows"]:
        raise ValueError("总数不符")
    def cell(text):
        return "'"+text if text.lstrip().startswith(("=","+","-","@")) else text
    for row,s in zip(table,songs):
        if row[:3] != [str(s["number"]),cell(s["title"]),cell(s["artist"])]:
            raise ValueError("导出顺序或标题不符")
    import unicodedata
    def pair(x):
        return tuple("".join(unicodedata.normalize("NFKC",x[k]).lower().split()) for k in ["title","artist"])
    if [pair(x) for x in songs] != list(dict.fromkeys(pair(r) for r in uses)):
        raise ValueError("重复或丢失")
    for r in uses:
        if pair(songs[r["song"]-1]) != pair(r):
            raise ValueError("用途编号不符")
    if len(actual["exceptions"])+sum(len(x["refs"]) for x in uses)!=len(raw):
        raise ValueError("来源未完整分配")
    def token(x):
        return x["wid"],x["role"],base(rules.get("titles",{}).get(x["wid"]+"|"+x["title"],x["title"]))
    checks = {}
    for site in SITES:
        reference = [t for t in raw if t["ref"].startswith(period+":"+site+":")]
        alone = [x for x in raw if x["site"]!=site]
        rows,_ = classify(period,w,alone,rules)
        other = {token(x) for x in rows}
        linked = {ref for t in uses for ref in t["refs"]}
        counts = Counter("included" if t["ref"] in linked else
                         next(x["reason"] for x in actual["exceptions"] if x["ref"]==t["ref"]) for t in reference)
        checks[site] = dict(raw=len(reference), disposition=dict(counts),
                            recovered_without_source=sum(bool(t["wid"]) and token(t) in other for t in reference))
    result = dict(quarter=period, verified=True, coverage="partial", table_rows=len(table), checks=checks,
                  note="保留作品映射和补证，移除一份季表后按作品、用途、曲名对照原始行。分母含排除项，不能推算全季召回率。")
    save(path/"acceptance.json",result)
    print(period,[(site,t["recovered_without_source"],t["raw"]) for site,t in checks.items()])


if __name__=="__main__":
    for period in ("2024-winter","2025-winter"):
        validate(period)
