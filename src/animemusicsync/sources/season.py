"""Public metadata only. Cached acquisition for the first draft."""

import hashlib
import html
import json
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

Row = dict[str, Any]
CAL = "https://cal.syoboi.jp/db.php?Command="
ANI = "https://graphql.anilist.co"
SEASONS = ("winter", "spring", "summer", "fall")


def norm(s: str) -> str:
    return re.sub(
        r"第(\d+)(期|クール|シリーズ)",
        r"\1\2",
        "".join(c for c in unicodedata.normalize("NFKC", s).casefold() if c.isalnum()),
    )


def encode(obj: object) -> bytes:
    return (
        json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


@dataclass
class Cache:
    root: Path
    offline: bool = False
    hits: int = 0
    requests: int = 0

    def fetch(self, url: str, query: str = "") -> str:
        if urlsplit(url).netloc not in {
            "cal.syoboi.jp",
            "graphql.anilist.co",
            "oto-atlas.com",
            "animemusicranking.com",
            "anime-song-info.com",
        } or not url.startswith("https://"):
            raise ValueError("来源不受支持")
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / hashlib.sha256(encode([url, query])).hexdigest()
        if path.exists():
            self.hits += 1
            return path.read_text(encoding="utf8")
        if self.offline or (self.root / "STOP").exists():
            raise RuntimeError("离线或已停访，缺少缓存 " + url)
        data = encode({"query": query}) if query else None
        for attempt in range(2):
            if self.requests:
                time.sleep(1.5)
            self.requests += 1
            try:
                request = Request(
                    url,
                    data=data,
                    headers={
                        "User-Agent": "AnimeMusicSync/1.0 (season metadata)",
                        **({"Content-Type": "application/json"} if data else {}),
                    },
                )
                with urlopen(request, timeout=25) as r:
                    body: str = r.read().decode()
                if query and json.loads(body).get("errors"):
                    raise ValueError("AniList 返回错误")
                if (
                    url.startswith(CAL)
                    and ET.fromstring(body).findtext(".//Code") != "200"
                ):
                    raise ValueError("日历未完整返回")
                if not body.strip():
                    raise ValueError("空响应")
                tmp = path.with_suffix(".tmp")
                tmp.write_text(body, encoding="utf8")
                tmp.replace(path)
                return body
            except HTTPError as e:
                if e.code in (429, 403, 503):
                    (self.root / "STOP").write_bytes(encode([e.code, url]))
                    raise
                if attempt or e.code < 500:
                    raise
            except OSError:
                if attempt:
                    raise
        raise RuntimeError("读取失败")


def elements(body: str, tag: str) -> list[dict[str, str]]:
    return [
        {el.tag: el.text or "" for el in row} for row in ET.fromstring(body).iter(tag)
    ]


def acquire(cache: Cache, period: str) -> Row:
    y, season = period.split("-")
    year = int(y)
    month = 1 + 3 * SEASONS.index(season)
    day = date(year, month, 1)
    end = date(year + int(month == 10), month + 3 if month < 10 else 1, 1)
    media: list[Row] = []
    for page in range(1, 21):
        query = (
            "{Page(page:%d,perPage:50){pageInfo{hasNextPage} media(type:ANIME,season:%s,seasonYear:%d,sort:ID,isAdult:false){id title{native} countryOfOrigin format startDate{year month day} endDate{year month day} episodes}}}"
            % (page, season.upper(), year)
        )
        part = json.loads(cache.fetch(ANI, query))["data"]["Page"]
        media.extend(part["media"])
        if not part["pageInfo"]["hasNextPage"]:
            break
    else:
        raise ValueError("季度分页未结束")
    movie_query = (
        "{Page(page:1,perPage:50){pageInfo{hasNextPage} media(type:ANIME,format:MOVIE,startDate_greater:%s,startDate_lesser:%s,sort:ID,isAdult:false){id title{native} countryOfOrigin format startDate{year month day} endDate{year month day} episodes}}}"
        % ((day - timedelta(days=1)).strftime("%Y%m%d"), end.strftime("%Y%m%d"))
    )
    movies = json.loads(cache.fetch(ANI, movie_query))["data"]["Page"]
    if movies["pageInfo"]["hasNextPage"]:
        raise ValueError("电影分页未结束")
    media = list({item["id"]: item for item in media + movies["media"]}.values())
    atlas_url = (
        f"https://oto-atlas.com/ja/anime/seasons/{period.replace('fall', 'autumn')}/"
    )
    atlas = atlas_rows(cache.fetch(atlas_url), atlas_url)
    names = elements(
        cache.fetch(CAL + "TitleLookup&TID=*&Fields=TID,Title"), "TitleItem"
    )
    targets = {
        norm(r["title"]["native"] or "") for r in media if r["countryOfOrigin"] == "JP"
    } | {norm(a["work"]) for a in atlas}
    ids = {r["TID"] for r in names if norm(r["Title"]) in targets}
    schedule: dict[str, dict[str, dict[int, str]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    weeks = []
    while day < end:
        until = min(end, day + timedelta(days=7))
        url = (
            CAL
            + f"ProgLookup&Range={day:%Y%m%d}_000000-{until:%Y%m%d}_000000&Fields=TID,Count,Flag,Deleted,StTime,ChID"
        )
        rows = elements(cache.fetch(url), "ProgItem")
        if len(rows) >= 5000:
            raise ValueError("播出表截断")
        weeks.append(url)
        for r in rows:
            if (
                r["Deleted"] == "0"
                and not int(r["Flag"] or 0) & 8
                and r["Count"].isdigit()
                and int(r["Count"]) > 0
                and str(day) <= r["StTime"][:10] < str(until)
            ):
                schedule[r["TID"]][r["ChID"]].setdefault(int(r["Count"]), r["StTime"])
        day = until
    ordered = sorted(ids | set(schedule), key=int)
    titles = []
    for start in range(0, len(ordered), 35):
        url = (
            CAL
            + "TitleLookup&TID="
            + ",".join(ordered[start : start + 35])
            + "&Fields=TID,Title,Cat,FirstYear,FirstMonth,FirstEndYear,FirstEndMonth,Comment"
        )
        titles.extend(elements(cache.fetch(url), "TitleItem"))
    if set(ordered) != {r["TID"] for r in titles}:
        raise ValueError("署名响应缺少作品")
    return dict(
        period=period,
        media=media,
        atlas=atlas,
        titles=titles,
        schedule=schedule,
        weeks=weeks,
    )


def clean(value: str) -> str:
    return " ".join(html.unescape(re.sub("<[^>]+>", "", value)).split())


def atlas_rows(body: str, url: str) -> list[Row]:
    result = []
    work = ""
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", body, re.S):
        head = re.search(r'<th scope="rowgroup"[^>]*>(.*?)</th>', tr, re.S)
        if head:
            work = clean(head[1])
        fields = {
            k: clean(v)
            for k, v in re.findall(
                r'<td [^>]*class="season-(role|song|artist)"[^>]*>(.*?)</td>', tr, re.S
            )
        }
        tag = re.search(r'<span class="theme-tag [^>]*>([^<]+)</span>', tr)
        role = re.fullmatch(
            r"(OP|ED|IN)\s*(\d*)", tag[1] if tag else fields.get("role", "")
        )
        if work and role and fields.get("song"):
            result.append(
                dict(
                    work=work,
                    role=role[1],
                    title=fields["song"],
                    artist=fields.get("artist", ""),
                    url=url,
                    note="、".join(
                        clean(n)
                        for n in re.findall(r"<small[^>]*>(.*?)</small>", tr, re.S)
                    ),
                )
            )
    if not result:
        raise ValueError("季度主表解析失败")
    return result
