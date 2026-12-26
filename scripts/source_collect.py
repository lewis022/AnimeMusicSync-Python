"""Metadata only. No account, player, catalogue, model or external packages."""
from datetime import datetime, timezone, timedelta
import html
import json
from pathlib import Path
import re
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/sources"
SEASONS = ("winter", "spring", "summer", "fall")
JST = timezone(timedelta(hours=9))
HOSTS = {"4th.chofutsu.com", "cal.syoboi.jp", "oto-atlas.com", "animemusicranking.com", "anime-song-info.com",
         "graphql.anilist.co", "myanimelist.net"}


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, query=None):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc not in HOSTS:
        raise ValueError("来源不在动画资料白名单")
    headers = {"User-Agent": "AnimeMusicSync/1.0 (season metadata)"}
    data = None
    if query:
        data = json.dumps({"query": query}).encode()
        headers["Content-Type"] = "application/json"
    with build_opener(NoRedirect).open(Request(url, data=data, headers=headers), timeout=22) as r:
        body = r.read().decode()
    if not query:
        return body
    result = json.loads(body)
    if result.get("errors"):
        raise ValueError("AniList 查询未完整返回")
    return result["data"]


def atlas(body, url):
    def clean(s):
        return ' '.join(html.unescape(re.sub('<[^>]*>', '', s)).split())
    work = None
    for tr in re.findall(r'<tr\b[^>]*>(.*?)</tr>', body, re.S):
        th = re.search(r'<th scope="rowgroup"[^>]*>(.*?)</th>', tr, re.S)
        if th:
            work = clean(th[1])
        fields = {k:clean(v) for k,v in re.findall(r'<td [^>]*class="season-(role|song|artist)"[^>]*>(.*?)</td>',tr,re.S)}
        tag = re.search(r'<span class="theme-tag [^>]*>([^<]+)</span>',tr)
        if tag:fields['role']=tag[1]
        role = re.match(r'^(OP|ED)\s*(\d*)$',fields.get('role',''))
        if work and role and fields.get('song') and 'artist' in fields:
            yield dict(usage_notes=[clean(x) for x in re.findall(r'<small[^>]*>(.*?)</small>',tr,re.S)],anime_title_ja=work,role=role[1],sequence=int(role[2] or 1),
                       title=fields['song'],artist=fields['artist'],sources=[url])


def ranking(body):
    parts=re.split(r'<h2[^>]*><a href="/ja/anime/(\d+)/"[^>]*>([^<]+)',body)
    for i in range(1,len(parts),3):
        aid,name,block=parts[i:i+3]
        for card in block.split('<p class="mt0 dib">')[1:]:
            fields=re.findall(r'^(.*?)</p>(?:</div>)?\s*<p[^>]*>(.*?)</p>(?:</div>)?\s*<p[^>]*>(.*?)</p>',card,re.S)
            if not fields:continue
            label,title,artist=[' '.join(html.unescape(re.sub('<[^>]+>','',v)).split()) for v in fields[0]]
            m=re.fullmatch(r'(?:第?\d+クール\s*)?(OP|ED)\s*(\d*)',label)
            if m and title:
                yield dict(anime_title_ja=html.unescape(name),role=m[1],sequence=int(m[2] or 1),title=title.strip('「」'),artist=artist,sources=['https://animemusicranking.com/ja/anime/'+aid+'/'])


def mal(body):
    items=[]
    for typ,section in re.findall(r'js-theme-songs (\w+)">(.*?)(?=js-theme-songs |\Z)',body,re.S):
        if typ not in ('opnening','opening','ending'):continue
        for cell in re.findall(r'<td[^>]*>((?:(?!</td>).)*?theme-song-artist.*?)</td>',section,re.S):
            raw=cell.split('<input')[0]
            label=html.unescape(re.sub('<[^>]*>','',raw))
            items.append(dict(role='ED' if typ=='ending' else 'OP',credit=' '.join(label.split())[:350]))
    return items


def anishima(body, url):
    for section in re.split(r"<h2[^>]*>", body)[1:]:
        header, _, rest = section.partition("</h2>")
        work = html.unescape(re.sub("<[^>]+>", "", header)).strip()
        for cell in re.findall(r"<li[^>]*>(.*?)</li>", rest.partition("</ul>")[0], re.S):
            line = html.unescape(re.sub("<[^>]+>", "", cell)).strip()
            m = re.fullmatch(r"(OP|ED)(\d*)[：:]\s*(.*?)\s+/\s+(.+)", line)
            if m:
                artist = re.split(r"（(?:\d+月|配信|発売|未定|[12]\d{3}年)", m[4])[0].strip()
                yield dict(anime_title_ja=work, role=m[1], sequence=int(m[2] or 1),
                           title=m[3].strip(), artist=artist, sources=[url])


def urls(period):
    y, season = period.split("-")
    slug = period.replace("fall", "autumn")
    month = SEASONS.index(season) * 3 + 1
    return {"atlas": f"https://oto-atlas.com/ja/anime/seasons/{slug}/",
            "ranking": f"https://animemusicranking.com/ja/season/{slug}/",
            "anishima": f"https://anime-song-info.com/{y}{month:02}-{season}-song/"}


def charts(period):
    folder = FOLDER / period
    for kind, url in urls(period).items():
        path = folder / (kind + ".json")
        if path.exists():
            continue
        try:
            body = fetch(url)
        except HTTPError as exc:
            if kind == "anishima" and exc.code in (403, 404):
                print(kind, exc.code, "缺源")
                continue
            raise
        rows = list(ranking(body) if kind == "ranking" else
                    (atlas if kind == "atlas" else anishima)(body, url))
        if kind in ("atlas","ranking"):
            pattern = (r'<span class="theme-tag [^>]*>([^<]+)' if kind=="atlas" else
                       r'<p class="mt0 dib">(.*?)</p>')
            labels = [re.sub(r"<[^>]+>", "", x).strip() for x in re.findall(pattern, body, re.S)]
            expected = sum(bool(re.search(r"(?:OP|ED)\s*\d*$", label)) for label in labels)
            if len(rows)!=expected:
                raise ValueError(f"{kind} 曲目行数变化，未覆盖原资料")
        if not rows:
            if kind == "anishima":
                print("第三方季表结构待核")
                continue
            raise ValueError(kind + " 未解析到曲目")
        print(period, kind, len(rows), flush=True)
        save(path, rows)


def anilist(period):
    year, season = period.split("-")
    quarter = SEASONS.index(season)
    month = quarter * 3 + 1
    lo = int(year)*10000 + month*100 + 1
    api = "https://graphql.anilist.co"
    folder = FOLDER / period
    if (folder/"schedule-stop.json").exists():
        print(period,"排期源已暂停，沿用日历")
        collect_credits(period)
        return
    path = folder / "scope.json"
    d = read(path) if path.exists() else dict(year=int(year), season=season, shows={}, pages={})
    first = f"season:{season.upper()},seasonYear:{year}"
    for index, condition in enumerate([first, f"startDate_lesser:{lo},endDate_greater:{lo-1}",
                                       f"startDate_lesser:{lo},status:RELEASING", first]):
        special = index == 3
        key = "special-review" if special else str(index)
        formats = "SPECIAL" if special else "TV,TV_SHORT,ONA"
        page = d["pages"].get(key, 1)
        while page:
            q = ('{Page(page:%d,perPage:50){pageInfo{hasNextPage} media(type:ANIME,countryOfOrigin:"JP",'
                 'format_in:[%s],sort:ID,%s){id idMal title{native} format startDate{year month day} '
                 'endDate{year month day} status siteUrl}}}') % (page, formats, condition)
            result = fetch(api, q)["Page"]
            for show in result["media"]:
                bucket = d.setdefault("special_review", {}) if special else d["shows"]
                bucket.setdefault(str(show["id"]), dict(show, via=[]))["via"].append(key)
            page = page+1 if result["pageInfo"]["hasNextPage"] else None
            d["pages"][key] = page
            save(path, d)
            time.sleep(2)
    origins = folder / "origin.json"
    meta = read(origins) if origins.exists() else {}
    todo = sorted(set(d["shows"]) - meta.keys())
    for n in range(0, len(todo), 50):
        ids = list(map(int, todo[n:n+50]))
        q = "{Page(perPage:50){media(id_in:%s){id season seasonYear episodes}}}" % ids
        for x in fetch(api, q)["Page"]["media"]:
            meta[str(x["id"])] = x
        save(origins, meta)
        time.sleep(2)
    start = int(datetime(int(year), month, 1, tzinfo=JST).timestamp())
    end = int(datetime(int(year)+(month == 10), (month+2)%12+1, 1, tzinfo=JST).timestamp())
    dates = folder / "scope-episodes.json"
    data = read(dates) if dates.exists() else {}
    while True:
        keys = [i for i in d["shows"] if i not in data or data[i]["next"]][:6]
        if not keys:
            break
        query = " ".join("a%d:Page(page:%d,perPage:50){pageInfo{hasNextPage} airingSchedules("
                         "mediaId:%d,airingAt_greater:%d,airingAt_lesser:%d,sort:TIME){episode airingAt}}"
                         % (int(i), data.get(i, {}).get("next", 1), int(i), start-1, end) for i in keys)
        try:
            batch = fetch(api, "{"+query+"}")
        except HTTPError as exc:
            if exc.code != 429:
                raise
            save(dates,data)
            save(folder/"schedule-stop.json",dict(source="AniList",status=429,
                 stage="airingSchedules",complete=sum(not r["next"] for r in data.values())))
            print(period,"排期限流，停止该来源，切换播出日历")
            break
        for i in keys:
            row = data.setdefault(i, {"next": 1, "episodes": []})
            response = batch["a"+i]
            row["episodes"].extend(response["airingSchedules"])
            row["next"] = row["next"]+1 if response["pageInfo"]["hasNextPage"] else None
        save(dates, data)
        time.sleep(3)
    collect_credits(period)


def collect_credits(period):
    folder = FOLDER / period
    d = read(folder/"scope.json")
    credits = folder / "scope-themes.json"
    records = read(credits) if credits.exists() else {}
    for i, show in d["shows"].items():
        if i in records and records[i]["status"] != "error":
            continue
        item = dict(title=show["title"]["native"], themes=[], status="no_mapping")
        if show["idMal"]:
            item["source"] = "https://myanimelist.net/anime/" + str(int(show["idMal"]))
            try:
                item["themes"] = mal(fetch(item["source"]))
                item["status"] = "review" if item["themes"] else "unverified"
            except HTTPError as exc:
                if exc.code in (403, 405, 429):
                    raise
                item["status"] = "error"
            except OSError:
                item["status"] = "unavailable"
            time.sleep(2)
        records[i] = item
        save(credits, records)


def next_period(period):
    y, season = period.split("-")
    q = SEASONS.index(season)
    return f"{int(y)+(q == 3)}-{SEASONS[(q+1)%4]}"


def collect(period):
    charts(period)
    charts(next_period(period))
    anilist(period)
    additional_pages(period)


def episode_page(body, wid, url):
    """Extract episode-specific OP/ED credits, including rows without a vocal credit."""
    chunks = re.split(r"<h3\b[^>]*>", body, flags=re.I)
    for chunk in chunks[1:]:
        header, _, rest = chunk.partition("</h3>")
        match = re.fullmatch(r"第(\d+)話(OP|ED)「(.+?)」", html.unescape(header.strip()))
        if not match:
            continue
        vocal = re.search(r">歌[：:]([^<\n]+)", rest)
        yield dict(wid=wid, role=match[2], title=match[3], note=match[1], sequence=int(match[1]),
                   artist=html.unescape(vocal[1]).strip() if vocal else "",url=url)


def additional_pages(period):
    folder = FOLDER/period
    if not (folder/"evidence.json").exists():
        return
    for page in read(folder/"evidence.json").get("episode_pages",[]):
        wid = str(int(page["wid"]))
        target = folder/f"episodes-{wid}.json"
        if target.exists():
            continue
        rows = list(episode_page(fetch(page["url"]),wid,page["url"]))
        if len(rows)!=page["count"]:
            raise ValueError("官网分集清单未完整解析")
        save(target,rows)
