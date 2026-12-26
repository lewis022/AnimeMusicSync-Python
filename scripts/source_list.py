"""Independent OP/ED evidence ledger. Only reads data/sources."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
from html import escape
import json
import re
import unicodedata

from source_collect import ROOT, FOLDER, SEASONS, collect, next_period, read, save
from season_rules import route

SITES = ("atlas", "ranking", "anishima")
OUT = ROOT / "reports" / "sources"


def key(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()) or text.strip()


def base(title):
    return key(re.split(r"(?i)\s*\(?feat\.", title)[0])


def local(text):
    m = re.fullmatch(r"(.+?) \(([^()]+)\)", text)
    if m and re.search("[ぁ-龯]", m[2]) and not re.search(r"(?i)cv[:.]|ver\.", m[2]):
        return m[2]
    return text


def intervals(notes):
    text = unicodedata.normalize("NFKC", notes).replace("～", "-").replace("~", "-").replace("、", ",")
    text = text.replace("#", "").replace(" ", "")
    if not text:
        return []
    ranges = []
    for token in text.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d*))?", token)
        if not m:
            return []
        lo = int(m[1])
        hi = lo if m[2] is None else int(m[2] or 99999)
        if hi < lo:
            return []
        ranges.append((lo, hi))
    return ranges


def overlap(note, aired):
    ranges = intervals(note)
    if not ranges or not aired:
        return None
    return any(lo <= ep <= hi for lo, hi in ranges for ep in aired)


def time_match(note, aired, period):
    if "年" not in note:
        return overlap(note, aired)
    # Japanese school/fiscal years begin in April.
    years = [int(y) for y in re.findall(r"(\d{4})年",note)]
    if not years:
        return None
    month = SEASONS.index(period[5:])*3+1
    y = int(period[:4])
    if "年度" in note:
        year = y - (month < 4)
        return years[0] <= year and (note.endswith("～") or year <= years[-1])
    return years[0] <= y and (note.endswith("～") or y <= years[-1]) if y not in years else None


def parse_credit(item):
    m = re.fullmatch(r'(?:(\d+):\s*)?"(.+?)" by (.+?)(?:\s*\(eps? ([\d,\s-]+)\))?', item["credit"])
    if not m:
        return None
    return dict(role=item["role"], title=local(m[2]), artist=local(m[3]), sequence=int(m[1] or 1),
                note=m[4] or "", original=item["credit"])


def load(period):
    folder = FOLDER / period
    def get(name):
        return read(folder / (name+".json"))
    scope = get("scope")
    if f"{scope['year']}-{scope['season']}" != period or any(scope["pages"].values()):
        raise ValueError("季度范围未完成")
    shows = scope["shows"]
    meta, dates, credits = get("origin"), get("scope-episodes"), get("scope-themes")
    rules = get("evidence") if (folder/"evidence.json").exists() else {}
    if (folder/"schedule-stop.json").exists():
        rules["calendar_fallback"]=True
    aliases = defaultdict(set)
    works = {}
    for i, show in shows.items():
        if i not in meta or ((i not in dates or dates[i]["next"]) and not rules.get("calendar_fallback")):
            raise ValueError(f"{i} 播出记录尚未完成")
        name = show["title"]["native"]
        aliases[key(name)].add(i)
        eps = sorted({e["episode"] for e in dates[i]["episodes"]}) if i in dates and not dates[i]["next"] else []
        decision = route(show, meta[i], period)
        works[i] = dict(work=name, format=show["format"], url=show["siteUrl"], aired=eps,
                        start=show["startDate"], end=show["endDate"], owner=decision,
                        status=credits.get(i, {}).get("status", "缺署名"))
    for i, x in scope.get("special_review", {}).items():
        works[i] = dict(work=x["title"]["native"], format="SPECIAL", url=x["siteUrl"],
                        aired=[], owner="review", status="特别篇待核")
    for i, x in rules.get("works", {}).items():
        works[i] = dict(x, aired=x.get("aired", []), status="补充来源")
        aliases[key(x["work"])].add(i)
    for name, i in rules.get("aliases", {}).items():
        if i not in works:
            raise ValueError(name)
        aliases[key(name)].add(i)
    raw = []
    for i, x in credits.items():
        if i not in works:
            continue
        for n, item in enumerate(x["themes"]):
            parsed = parse_credit(item)
            raw.append(dict(parsed or dict(title="", artist="", original=item["credit"], note="",
                                           role=item["role"], sequence=1),
                            ref=f"mal:{i}:{n}", site="mal", wid=i, url=x.get("source",""), work=works[i]["work"]))
    calendar = get("calendar")
    schedule = get("schedule")
    for i, tid in get("calendar-map").items():
        w = works[i]
        src = calendar[tid]
        url = f"https://cal.syoboi.jp/tid/{tid}/subtitle"
        w["schedule_url"] = url
        if not w["aired"]:
            channels = defaultdict(list)
            for entry in schedule.get(tid, []):
                # https://docs.cal.syoboi.jp/spec/proginfo-flag/  0x08 = repeat
                if rules.get("ignore_reruns") and int(entry.get("Flag") or 0) & 8:
                    continue
                if int(entry["Count"]) > 0:
                    channels[entry["ChID"]].append(int(entry["Count"]))
            if channels:
                w["aired"] = sorted(set(max(channels.values(), key=lambda x:(max(x),len(x)))))
                w["schedule_fallback"] = True
        for n, t in enumerate(src["credits"]):
            raw.append(dict(t, site="calendar", wid=i, work=w["work"], url=url, ref=f"calendar:{tid}:{n}"))
    for i, update in rules.get("corrections", {}).items():
        works[i].update(update)
    if rules.get('episode_switches'):
        from source_calendar import alternate_credits
        raw.extend(list(alternate_credits(folder,works,raw)))
    by_song = defaultdict(set)
    for r in raw:
        by_song[r["role"], base(r["title"])].add(r["wid"])
    def resolve(name, role, title):
        ids = aliases.get(key(name), set())
        if len(ids) == 1:
            return next(iter(ids))
        choices = {i for i in by_song[role, base(title)] if len(key(name)) >= 3
                   and key(works[i]["work"])[:3] == key(name)[:3]}
        return next(iter(choices)) if len(choices)==1 else ""
    charts = []
    for window in (period, next_period(period)):
        for site in SITES:
            path = FOLDER/window/(site+".json")
            if not path.exists() and site=="anishima":
                continue
            for n, t in enumerate(read(path)):
                name = t["anime_title_ja"]
                wid = resolve(name, t["role"], t["title"])
                if window != period and (not wid or works[wid]["owner"] != "full"):
                    continue
                charts.append(dict(ref=f"{window}:{site}:{n}", site=site, wid=wid, work=name,
                                   title=t["title"].strip("「」"), artist=t["artist"], role=t["role"],
                                   sequence=t["sequence"], note="、".join(t.get("usage_notes", [])),
                                   url=t["sources"][0]))
    supplements = list(rules.get("songs",[]))
    for page in rules.get("episode_pages",[]):
        rows = get(f"episodes-{int(page['wid'])}")
        if len(rows) != page["count"]:
            raise ValueError("分集缺页")
        supplements.extend(rows)
    extra = [dict(t, site=t.get("site","official"), ref=f"official:{n}", work=works[t["wid"]]["work"],
                  sequence=t.get("sequence",1), note=t.get("note","")) for n,t in enumerate(supplements)]
    raw.sort(key=lambda x:x["site"]=="mal")
    return works, extra+charts+raw, rules


def check_versions(records, works):
    """Retain raw evidence and isolate reversed fields or obsolete same-title performances."""
    signatures=defaultdict(set)
    active=defaultdict(set)
    for r in records:
        if not r["wid"] or not r["artist"]:
            continue
        group=(r["wid"],r["role"],key(r["title"]))
        signatures[group,key(r["artist"])].add(r["site"])
        w=works[r["wid"]]
        if w["owner"]=="normal" and overlap(r["note"],w["aired"]):
            active[group].add(key(r["artist"]))
    keep,removed=[],[]
    for r in records:
        group=(r["wid"],r["role"],key(r["title"]))
        reverse=(r["wid"],r["role"],key(r["artist"]))
        if r["wid"] and r["artist"] and group!=reverse and len(signatures[reverse,group[2]]-{r["site"]})>=2:
            removed.append(dict(r,reason="至少两站反向署名，隔离疑似颠倒"))
        elif (r["artist"] and active[group] and key(r["artist"]) not in active[group]
              and overlap(r["note"],works[r["wid"]]["aired"]) is False):
            removed.append(dict(r,reason="同名异唱，分集不在本季"))
        else:
            keep.append(r)
    return keep,removed


def classify(period, works, records, rules):
    groups = defaultdict(list)
    rejected = []
    by_name = rules.get("exclude", {})
    links = rules.get("titles", {})
    variants = {(r["wid"],r["role"],base(r["title"])):[] for r in records if r.get("variant")}
    for r in records:
        if r.get("variant"):
            variants[r["wid"],r["role"],base(r["title"])].append(r)
    if rules.get("check_versions"):
        records, adjustments = check_versions(records, works)
        rejected.extend(adjustments)
    for r in records:
        wid = r["wid"]
        if not wid:
            rejected.append(dict(r, reason=by_name.get(r["work"], "待核作品")))
            continue
        w = works[wid]
        if not r["title"] or r["title"] in ("未定","未発表","不明","-"):
            rejected.append(dict(r, reason="待核原始署名"))
            continue
        if r["artist"] in rules.get("old_performers",{}).get(wid+"|"+r["title"],[]):
            rejected.append(dict(r,reason="旧演唱版本"))
            continue
        k = base(links.get(wid+"|"+r["title"],r["title"]))
        split = variants.get((wid,r["role"],k))
        if split:
            matches = [v for v in split if v["note"] == r["note"]]
            if not matches:
                rejected.append(dict(r,reason="拆分为分集演唱版本"))
                continue
            k += "|" + matches[0]["variant"]
        groups[wid, r["role"], k].append(r)
    role_counts = Counter((wid,role) for wid,role,k in groups)
    rows = []
    for (wid, role, k), group in groups.items():
        w = works[wid]
        reason = ""
        if w["owner"] not in ("full","normal"):
            reason = "归入 "+w["owner"][6:] if w["owner"].startswith("defer:") else ("待核连续性" if w["owner"]=="review" else w["owner"])
        sites = {"mal" if "myanimelist.net/" in r["url"] else r["site"] for r in group}
        tests = [time_match(r["note"],w["aired"],period) for r in group]
        if not reason and w["owner"] != "full" and "official" not in sites:
            if False in tests and True in tests:
                reason = "待核分集冲突"
            elif False in tests and True not in tests:
                reason = "分集不在本季"
            elif not w["aired"] and not (sites & set(SITES) and len(sites)>=2):
                reason = "待核播出"
            elif not sites.intersection(SITES) and True not in tests and not (
                    role_counts[wid, role] == 1 and {"mal","calendar"} <= sites and w["aired"]):
                start = w["start"]
                is_new = start["year"]==int(period[:4]) and start["month"] and (start["month"]-1)//3==SEASONS.index(period[5:])
                if not is_new or not w["end"].get("year") or (w["end"]["year"],w["end"].get("month") or 12) > (int(period[:4]),3*(SEASONS.index(period[5:])+1)):
                    reason = "待核续播分集"
        first = group[0]
        title = first["title"]
        artist = next((r["artist"] for r in group if r["artist"]), "")
        if not artist and not reason:
            reason = "待核歌手"
        override = rules.get("decisions",{}).get(wid+"|"+role+"|"+k)
        if override:
            reason = override["reason"]
        if reason:
            rejected.extend(dict(r, reason=reason, ruling=override) for r in group)
            continue
        title = rules.get("display", {}).get(wid+"|"+title, title)
        notes = list(dict.fromkeys(r["site"]+" "+r["note"] for r in group if r["note"]))
        artists = list(dict.fromkeys(r["artist"] for r in group if r["artist"]))
        sources = [r["url"] for r in group]+[w["url"]]
        if w.get("schedule_fallback"):
            sources.append(w["schedule_url"])
        if override:
            sources.append(override["url"])
        rows.append(dict(wid=wid, work=w["work"], role=role, sequence=first["sequence"],
                         title=title, artist=artist, artists=artists, episodes=notes,
                         quarter=period, ownership="连续半年番" if w["owner"]=="full" else "当季",
                         sites=sorted(sites), urls=list(dict.fromkeys(sources)),
                         refs=[r["ref"] for r in group]))
    rows.sort(key=lambda r:(key(r["work"]),r["role"]=="ED",r["sequence"],r["title"]))
    for i in rules.get("same_performance",[]):
        for r in rows:
            if r["wid"]==i and r["role"]=="ED":
                op = next((t for t in rows if t["wid"]==i and t["role"]=="OP" and base(t["title"])==base(r["title"])),None)
                if op:
                    r["title"], r["artist"] = op["title"], op["artist"]
    return rows, rejected


def identity(text):
    return "".join(unicodedata.normalize("NFKC",text).casefold().split())


def unique_songs(rows):
    songs = {}
    for r in rows:
        k = (identity(r["title"]),identity(r["artist"]))
        if k not in songs:
            songs[k] = dict(number=len(songs)+1,title=r["title"],artist=r["artist"],uses=[])
        song = songs[k]
        r["song"] = song["number"]
        song["uses"].append({f:r[f] for f in ("wid","work","role","sequence","episodes","urls")})
    return list(songs.values())


def audit(period, works, records, rows, rejected, songs):
    refs = [t["ref"] for t in records]
    used = [k for x in rows for k in x["refs"]]
    dropped = [x["ref"] for x in rejected]
    if len(set(refs)) != len(refs) or Counter(used+dropped)!=Counter(refs):
        raise ValueError("原始记录遗漏或重复")
    if not songs or sum(len(t["uses"]) for t in songs)!=len(rows):
        raise ValueError("检索清单缺项")
    for x in rows:
        if (not all(x[k] for k in ("work","title","artist","urls","refs"))
                or x["role"] not in ("OP","ED") or x["quarter"]!=period
                or works[x["wid"]]["owner"] not in ("normal","full")):
            raise ValueError("用途信息或归属不完整")
    episode_gaps = [i for i,w in works.items() if not w["aired"]]
    pending = [x for x in rejected if x["reason"].startswith("待核")]
    main = {x["wid"] for x in rows}
    return dict(period=period, technical_checks="passed", coverage="partial",
                works_in_scope=len(works), works_with_songs=len(main),
                works_without_rows=sorted(works.keys()-main), no_episode_data=episode_gaps,
                raw=len(refs), accounted=len(used)+len(dropped), linked=len(used),
                by_source=dict(Counter(x["site"] for x in records)),
                usage_rows=len(rows), unique_queries=len(songs), role_counts=dict(Counter(t["role"] for t in rows)),
                multi_source=sum(len(t["sites"])>1 for t in rows),
                single_source=sum(len(t["sites"])==1 for t in rows),
                without_charts=sum(not set(t["sites"]).intersection(SITES) for t in rows),
                pending_records=len(pending), pending_works=len({x["work"] for x in pending}),
                reasons=dict(Counter(t["reason"] for t in rejected)))


def write_csv(path, headers, values):
    with path.open("w",encoding="utf-8-sig",newline="") as out:
        writer = csv.writer(out)
        writer.writerow(headers)
        for line in values:
            writer.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(("=","+","-","@")) else v
                             for v in line])


def export(period, w, records, rows, rejected, output=None):
    songs = unique_songs(rows)
    stats = audit(period,w,records,rows,rejected,songs)
    folder = (output or OUT)/period
    folder.mkdir(parents=True,exist_ok=True)
    save(folder/"songs.json",dict(quarter=period,coverage="partial",songs=songs))
    unavailable = [x for x in rejected if x["reason"]=="待核歌手"]
    write_csv(folder/"season.csv",["作品","用途","歌名","歌手","使用集数","归属季度","检索编号","证据状态","来源"],
              sorted([[r["work"],r["role"],r["title"],r["artist"]," / ".join(r["episodes"]) or "未注明",period,
                       r["song"],"多源" if len(r["sites"])>1 else "单源"," ".join(r["urls"])] for r in rows] +
                     [[r["work"],r["role"],r["title"],"待核",r["note"],period,"","待核歌手",r["url"]] for r in unavailable],
                     key=lambda r:(key(r[0]),r[1]=="ED")))
    stats["incomplete_credits"] = len(unavailable)
    save(folder/"validation.json",stats)
    save(folder/"evidence.json",dict(works=w,records=records,uses=rows,exceptions=rejected))
    write_csv(folder/"songs.csv",["编号","歌名","演唱","作品及用途","季度","证据链接"],
              ([s["number"],s["title"],s["artist"]," / ".join(t["work"]+" "+t["role"] for t in s["uses"]),
                period," ".join(dict.fromkeys(u for t in s["uses"] for u in t["urls"]))] for s in songs))
    write_csv(folder/"uses.csv",["歌曲编号","作品","用途","歌名","演唱","使用集数（各来源原编号）","归属","季度","来源","证据","其他署名"],
              ([r["song"],r["work"],r["role"],r["title"],r["artist"]," / ".join(r["episodes"]) or "未注明",
                r["ownership"],period," / ".join(r["sites"])," ".join(r["urls"])," / ".join(r["artists"][1:])] for r in rows))
    write_csv(folder/"exceptions.csv",["处理原因","作品","用途","曲名","歌手","集数","来源","原始编号","裁定资料"],
              ([r["reason"],r["work"],r["role"],r["title"] or r.get("original"),r["artist"],r["note"],r["url"],r["ref"],
                (r.get("ruling") or {}).get("url","")] for r in rejected))
    matched = Counter(r["wid"] for r in rows)
    write_csv(folder/"works.csv",["作品","类型","已收用途","归属标记","季度播出集号","署名状态","来源","补充分集来源"],
              ([x["work"],x["format"],matched[i],x["owner"],",".join(map(str,x["aired"])),x["status"],x["url"],
                x.get("schedule_url","")] for i,x in w.items()))
    from source_report import render
    (folder/"index.html").write_text(render(stats,rows,rejected,w),encoding="utf8")
    return stats


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("year",type=int,choices=range(1960,2101),metavar="YEAR")
    parser.add_argument("quarter",type=int,choices=range(1,5))
    parser.add_argument("--collect",action="store_true")
    args = parser.parse_args()
    period = f"{args.year}-{SEASONS[args.quarter-1]}"
    if args.collect:
        from source_calendar import download
        collect(period)
        download(period)
    w,r,u = load(period)
    a,b = classify(period,w,r,u)
    report = export(period,w,r,a,b)
    print(period,report["unique_queries"],"首",len(a),"条用途",report["multi_source"],"条多源",report["pending_records"],"条原始待核")


if __name__=="__main__":
    main()
