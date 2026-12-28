"""Only mechanical readings or independent artist agreement on a soundtrack tag."""

import re
import unicodedata
from collections import defaultdict

from animemusicsync.sources.season import SEASONS, Row

KANA = dict(
    zip(
        "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲンガギグゲゴザジズゼゾダヂヅデドバビブベボパピプペポ",
        "a i u e o ka ki ku ke ko sa shi su se so ta chi tsu te to na ni nu ne no ha hi fu he ho ma mi mu me mo ya yu yo ra ri ru re ro wa wo n ga gi gu ge go za ji zu ze zo da ji zu de do ba bi bu be bo pa pi pu pe po".split(),
        strict=True,
    )
)


def reading(title: str) -> str:
    value = unicodedata.normalize("NFKC", title)
    value = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in value)
    if len(value) < 4 or any(c not in KANA for c in value):
        return ""
    return "".join(KANA[c] for c in value)


def timely(period: str, song: Row) -> bool:
    date = song.get("releaseDate") or ""
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        return False
    year, season = period.split("-")
    delta = (
        (int(date[:4]) - int(year)) * 12
        + int(date[5:7])
        - 1
        - SEASONS.index(season) * 3
    )
    return -1 <= delta <= 3


def annotated(uses: list[Row], data: dict[str, list[Row]]) -> list[Row]:
    tags: dict[tuple[str, str], dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    candidates: dict[int, tuple[str, str]] = {}
    for c in uses:
        if (
            not c.get("language_period")
            or c["blocked"]
            or c["role"] not in ("OP", "ED")
        ):
            continue
        hits = data.get(c["term"], [])
        if not hits:
            continue
        s = hits[0]
        if (
            not timely(c["language_period"], s)
            or s["artistName"].casefold() != c["artist"].casefold()
        ):
            continue
        m = re.fullmatch(
            re.escape(c["title"]) + r" \(from ([^()]{5,80})\)", s["name"], re.I
        )
        if not m or re.search(
            r"\b(?:mix|version|edit|live|remix|karaoke|cover|acoustic|dub)\b",
            m[1],
            re.I,
        ):
            continue
        k = (c["wid"], m[1].casefold())
        tags[k][c["role"]].add(s["artistName"].casefold())
        candidates[c["line"]] = (m[1].casefold(), s["name"])
    out = []
    for u in uses:
        if u.get("line") in candidates:
            suffix, name = candidates[u["line"]]
            pair = tags[u["wid"], suffix]
            if len(pair["OP"]) == len(pair["ED"]) == 1 and pair["OP"] != pair["ED"]:
                u = dict(u, paired_title=name)
        out.append(u)
    return out
