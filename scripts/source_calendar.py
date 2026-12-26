"""Syoboi Calendar schedule and credit metadata. Keep no media or staff biographies."""
from collections import Counter, defaultdict
import re
import xml.etree.ElementTree as ET
import time
from source_collect import FOLDER, SEASONS, fetch, read, save

ENDPOINT = "https://cal.syoboi.jp/db.php?Command="


def elements(xml, kind):
    root = ET.fromstring(xml)
    if kind == "ProgItem" and root.findtext(".//Code") == "404":
        return []
    if root.findtext(".//Code") not in ("200", None):
        raise ValueError(root.findtext(".//Message"))
    return [{v.tag: v.text or "" for v in t} for t in root.iter(kind)]


def parse(text):
    for block in re.split(r"(?m)^\*", text):
        m = re.match(r'(オープニング|エンディング)(?:テーマ|主題歌)?(\d*)[ 　]*[「『](.+?)[」』]', block)
        if not m:
            continue
        singers = re.findall(r"(?m)^:[^:\r\n]*(?:歌|歌唱|ボーカル|アーティスト):([^\r\n]+)",block)
        usage = re.search(r"使用話数:([^\r\n]+)",block)
        yield dict(title=m[3],role="OP" if m[1]=="オープニング" else "ED",sequence=int(m[2] or 1),
                   artist=" / ".join(dict.fromkeys(singers)),note=usage[1].strip() if usage else "")


def download(period, names=None):
    from source_list import key
    y, q = period.split("-")
    month = SEASONS.index(q)*3+1
    folder = FOLDER/period
    scope = read(folder/"scope.json")["shows"]
    rules = read(folder/"evidence.json") if (folder/"evidence.json").exists() else {}
    if names is None:
        names = elements(fetch(ENDPOINT+"TitleLookup&TID=*&Fields=TID,Title"), "TitleItem")
    index = defaultdict(set)
    for x in names:
        index[key(x["Title"])].add(x["TID"])
    mapped = folder/"calendar-map.json"
    ids = read(mapped) if mapped.exists() else {}
    for i, x in scope.items():
        match = index[key(x["title"]["native"])]
        if len(match)==1:
            ids[i] = next(iter(match))
    ids.update(rules.get("calendar",{}))
    path = folder/"calendar.json"
    source = read(path) if path.exists() else {}
    todo = sorted(set(ids.values())-source.keys(), key=int)
    for n in range(0,len(todo),60):
        url = ENDPOINT+"TitleLookup&TID="+",".join(todo[n:n+60])+"&Fields=TID,Title,Comment,FirstYear,FirstMonth,FirstEndYear,FirstEndMonth"
        for t in elements(fetch(url),"TitleItem"):
            text = t.pop("Comment")
            t["credits"] = list(parse(text))
            t["unparsed"] = [v for v in re.findall(r"(?m)^\*((?:オープニング|エンディング)[^\r\n]+)",text)
                             if not any(c["title"] in v for c in t["credits"])]
            source[t["TID"]] = t
        save(path, source)
        time.sleep(1)
    if not path.exists():
        save(path,source)
    save(folder/"calendar-map.json",ids)
    # Use a single channel's schedule per title. Repeats on later networks
    # must not expand the original episode range.
    when = f"{y}{month:02}01_000000-{int(y)+(month==10)}{(month+2)%12+1:02}01_000000"
    dates = read(folder/"scope-episodes.json")
    path = folder/"schedule.json"
    sched = read(path) if path.exists() else {}
    need = sorted({tid for i,tid in ids.items() if dates.get(i,{}).get("next") or not dates.get(i,{}).get("episodes")} - sched.keys())
    for n in range(0,len(need),15):
        batch = need[n:n+15]
        url = ENDPOINT+"ProgLookup&Range="+when+"&TID="+",".join(batch)+"&Fields=TID,Count,StTime,ChID,Flag,Deleted"
        rows = elements(fetch(url),"ProgItem")
        if len(rows)>=5000:
            raise ValueError("播出数据截断")
        for tid in batch:
            sched[tid] = [r for r in rows if r["TID"]==tid and r["Deleted"]=="0" and r["Count"].isdigit()]
        save(path,sched)
        time.sleep(1)
    if not path.exists():
        save(path,sched)


def swap(header, line):
    """Only explicit ED usage, never a missing OP or an insert."""
    title=re.fullmatch(r'オープニング(?:テーマ|主題歌)?\d*[ 　]*[「『](.+?)[」』]',header)
    m=re.fullmatch(r'-(?:#[\d、#]+はオープニング(?:テーマ)?なし、)?'
                   r'(#[\d、#]+)は(?:オープニング(?:テーマ)?なし、)?(?:オープニング映像を)?'
                   r'エンディング(?:テーマ)?として(?:使用|、.*挿入歌として使用)',line)
    if not title or not m:
        return None
    return title[1],set(map(int,re.findall(r'\d+',m[1])))

def alternate_credits(folder, works, records):
    """Require an explicit episode switch and one matching primary credit."""
    from source_list import key
    notes=read(folder/'usage-notes.json')
    for i,tid in read(folder/'calendar-map.json').items():
        for n,(header,line) in enumerate(notes.get(tid,[])):
            pair=swap(header,line)
            if not pair:
                continue
            title,eps=pair
            primary=[r for r in records if r['site']=='calendar' and r['wid']==i and
                     r['role']=='OP' and key(r['title'])==key(title)]
            if len(primary)!=1 or not primary[0]['artist']:
                continue
            yield dict(primary[0],role='ED',ref=f'calendar-switch:{tid}:{n}',
                       note=','.join(map(str,sorted(eps))),url='https://cal.syoboi.jp/tid/'+tid)
