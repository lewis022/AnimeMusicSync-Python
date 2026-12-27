"""Independent source rows are only loaded after verifying the frozen draft."""

import re
from collections import Counter
from pathlib import Path

from .freeze import read_frozen
from .season import SEASONS, Cache, Row, clean, norm


def ranking(body: str) -> list[Row]:
    parts = re.split(r'<h2[^>]*><a href="/ja/anime/(\d+)/"[^>]*>([^<]+)', body)
    rows = []
    for index in range(1, len(parts), 3):
        aid, name, block = parts[index : index + 3]
        for card in block.split('<p class="mt0 dib">')[1:]:
            fields = card.split("</p>", 3)[:3]
            if len(fields) < 3:
                raise ValueError("榜单字段不完整")
            label, title, artist = map(clean, fields[:3])
            role = re.fullmatch(
                r"(?:第?\d+クール\s*)?(OP|ED|挿入歌|主題歌)\s*\d*", label
            )
            if not role and (label or not title or not artist):
                raise ValueError("未识别榜单用途 " + label)
            rows.append(
                dict(
                    source="ranking",
                    work=clean(name),
                    role={"挿入歌": "IN", "主題歌": "THEME"}.get(role[1], role[1])
                    if role
                    else "UNKNOWN",
                    title=title.strip("「」"),
                    artist=artist,
                    url="https://animemusicranking.com/ja/anime/" + aid + "/",
                    label=label,
                )
            )
    return rows


def work_heading(name: str) -> str:
    return re.sub(r"\s*[|｜]\s*OP・ED\s*$", "", name)


def anishima(body: str, url: str) -> list[Row]:
    rows = []
    for section in re.split(r"<h2[^>]*>", body)[1:]:
        name, _, rest = section.partition("</h2>")
        for cell in re.findall(
            r"<li[^>]*>(.*?)</li>", rest.partition("</ul>")[0], re.S
        ):
            m = re.fullmatch(
                r"(OP|ED|挿入歌|主題歌)\d*[：:]\s*(.*?)\s+/\s+(.+)", clean(cell)
            )
            if m:
                artist = re.split(r"（(?:\d+月|配信|発売|未定|[12]\d{3}年)", m[3])[
                    0
                ].strip()
                rows.append(
                    dict(
                        source="anishima",
                        work=work_heading(clean(name)),
                        role={"挿入歌": "IN", "主題歌": "THEME"}.get(m[1], m[1]),
                        title=m[2].strip(),
                        artist=artist,
                        url=url,
                    )
                )
    return rows


def compare(draft: Row, rows: list[Row]) -> list[Row]:
    aliases = draft["aliases"]

    def key(v: str) -> str:
        return str(aliases.get(norm(v), norm(v)))

    out = []
    for row in rows:
        hits = [
            i
            for i, c in enumerate(draft["candidates"])
            if key(row["work"]) == key(c["work"])
            and row["role"] == c["role"]
            and norm(c["title"]) == norm(row["title"])
        ]
        signed = [
            i
            for i in hits
            if norm(draft["candidates"][i]["artist"]) == norm(row["artist"])
        ]
        out.append(dict(row, usage=hits, signed=signed))
    return out


def holdout(out: Path, cache: Cache) -> list[Row]:
    d = read_frozen(out)
    year, season = d["period"].split("-")
    rank = f"https://animemusicranking.com/ja/season/{year}-{season.replace('fall', 'autumn')}/"
    info = f"https://anime-song-info.com/{year}{SEASONS.index(season) * 3 + 1:02}-{season.replace('fall', 'autumn')}-song/"
    if year == "2020":
        info = info.replace("-song/", "-anime-song/")
    # The winter quarter endpoint returned 404. Never substitute annual credits.
    a = [] if d["period"] == "2020-winter" else ranking(cache.fetch(rank))
    b = anishima(cache.fetch(info), info)
    if (not a and d["period"] != "2020-winter") or not b:
        raise ValueError("对照缺源")
    return a + b


def metrics(rows: list[Row]) -> Row:
    return dict(
        total=len(rows),
        usage=sum(bool(r["usage"]) for r in rows),
        signed=sum(bool(r["signed"]) for r in rows),
        roles=dict(Counter(r["role"] for r in rows)),
    )
