# Adapted from publish/anime-music-sync/scripts/core.py
# Copyright (c) 2026 AnimeMusicSync contributors. MIT, see publish/anime-music-sync/LICENSE.
import re
import unicodedata
from typing import TypedDict


class Manifest(TypedDict):
    name: str
    ids: list[str]


def validate(data: object, *, preview: bool = False) -> Manifest:
    if not isinstance(data, dict) or set(data) != {"name", "ids"}:
        raise ValueError("expected a complete manifest with only name and ids")
    name, ids = data["name"], data["ids"]
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("playlist name")
    if not isinstance(ids, list) or (not preview and not ids):
        raise ValueError("ordered song list")
    if any(not isinstance(i, str) or not re.fullmatch("[0-9]+", i) for i in ids):
        raise ValueError("catalog ID")
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate ID")
    return Manifest(name=name, ids=ids)


def norm(t):
    return "".join(
        c for c in unicodedata.normalize("NFKC", t).casefold() if c.isalnum()
    )


def build(data, resolve) -> Manifest:
    if data.get("storefront") != "cn":
        raise ValueError("CN only")
    ids = []
    codes = {}
    seen = {}
    names = {}
    for t in sorted(
        data["themes"],
        key=lambda t: (
            norm(t["anime_title_ja"]),
            t["role"] == "ED",
            t.get("sequence", 1),
        ),
    ):
        c = t.get("candidate") or {}
        if c.get("match_status") != "A":
            continue
        if resolve(t) not in ("normal", "full"):
            continue
        if (
            c.get("version") != "studio"
            or not t["title"].strip()
            or not t["artist"].strip()
        ):
            raise ValueError("unverified version or metadata")
        if type(t.get("sequence", 1)) is not int or t.get("sequence", 1) < 1:
            raise ValueError("sequence")
        if not re.fullmatch("[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", c["isrc"]):
            raise ValueError("ISRC")
        i, code = c["song_id"], c["isrc"]
        if (
            not i.isdecimal()
            or not code
            or t["role"] not in ("OP", "ED")
            or not t["sources"]
        ):
            raise ValueError("invalid A")
        if seen.setdefault(i, code) != code:
            raise ValueError("ID conflict")
        if code in codes:
            continue
        key = (norm(t["title"]), norm(t["artist"]), c.get("version", "studio"))
        if key in names:
            raise ValueError("possible duplicate")
        names[key] = code
        codes[code] = i
        ids.append(i)
    season = dict(winter="冬", spring="春", summer="夏", fall="秋")[data["season"]]
    return validate(dict(name=f"{data['year']} {season}季番 OP&ED", ids=ids), preview=True)
