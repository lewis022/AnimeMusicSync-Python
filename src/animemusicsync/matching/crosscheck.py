"""Metadata audit. The reference functions do not receive the chosen catalog ID."""

import re
from collections import defaultdict
from urllib.parse import urlsplit

from animemusicsync.matching.audit import reference, text
from animemusicsync.matching.recordings import EXCLUDED, album_id, artist, choose
from animemusicsync.sources.season import SEASONS, Row, norm


def term(c: Row) -> str:
    return f"{c['title']} {c['artist']}".strip()


def compact(s: str) -> str:
    # Ignore spacing at Japanese boundaries, preserve word breaks inside Latin names.
    return re.sub(r"(?<![a-z0-9]) | (?![a-z0-9])", "", text(s))


def credit_equal(a: str, b: str) -> bool:
    if compact(a) == compact(b):
        return True
    return "(" in text(a) and "(" in text(b) and artist(a) == artist(b)


class Catalog:
    def __init__(self, cache: dict[str, list[Row]]) -> None:
        self.cache = cache
        self.links: dict[str, set[tuple[str, str]]] = defaultdict(set)
        for k, records in cache.items():
            if k.startswith("songs:"):
                for r in records:
                    if r["id"] in k[6:].split(","):
                        self.links[r["id"]].add((r["artist_id"], r["name"]))

    def linked(self, name: str, s: Row) -> str:
        candidates = self.cache.get("artist:" + name, [])
        if (
            not candidates
            or candidates[0]["name"] != s["artistName"]
            or sum(c["name"] == s["artistName"] for c in candidates) != 1
        ):
            return ""
        top = candidates[0]
        return (
            str(top["id"])
            if self.links.get(s["id"]) == {(top["id"], top["name"])}
            else ""
        )

    def check(self, c: Row, terms: list[str]) -> Row:
        queries = sorted(set(terms).intersection(self.cache))
        songs = [
            s
            for t in queries
            for s in self.cache[t]
            if compact(s["name"]) == compact(c["title"])
        ]
        matched = []
        ids = set()
        doubtful = set()
        for song in songs:
            if not credit_equal(c["artist"], song["artistName"]):
                aid = self.linked(c["artist"], song)
                if not aid:
                    doubtful.add(song["artistName"])
                    continue
                ids.add(aid)
            matched.append(song)
        result: Row = dict(
            queries=queries,
            artist_ids=sorted(ids),
            isrc="",
            reason="",
            catalog_ids=sorted({s["id"] for s in matched}),
        )
        if not queries:
            result["reason"] = "缺检索缓存"
        elif not songs:
            result["reason"] = "检索未见同名完整版"
        elif not matched:
            result["reason"] = "署名无唯一对应"
        elif len(ids) > 1 or doubtful.intersection(s["artistName"] for s in matched):
            result["reason"] = "艺人编号不一致或缺失"
        elif not all(album_id(s) for s in matched):
            result["reason"] = "国区标识异常"
        else:
            # Compare the entire compatible pool before ignoring live-only album editions.
            normalized = [
                dict(s, name=c["title"], artistName=c["artist"]) for s in matched
            ]
            clean = [
                s
                for s in normalized
                if not re.search(r"\blive\b|现场", s["albumName"] or "", re.I)
            ]
            if (
                len(clean) != len(normalized)
                and clean
                and len({s["isrc"] for s in normalized}) == 1
                and all(s.get("durationInMillis") for s in normalized)
            ):
                lengths = [s["durationInMillis"] for s in normalized]
                if max(lengths) - min(lengths) <= 3000:
                    normalized = clean
            if EXCLUDED.search(c["title"]) or any(
                EXCLUDED.search(s["albumName"] or "") for s in normalized
            ):
                result["reason"] = "录音版本存疑"
            else:
                result["isrc"], result["reason"] = reference(c, normalized)
            result["catalog_ids"] = sorted({s["id"] for s in normalized})
            result["method"] = "艺人编号交叉" if ids else "同署名或角色全名单"
        return result


def premiere(work: Row, period: str) -> bool:
    y, part = period.split("-")
    start = work.get("start") or {}
    month = int(start.get("month") or 0)
    return (
        str(start.get("year")) == y
        and 1 <= month <= 12
        and SEASONS[(month - 1) // 3] == part
    )


def canonical(work: str, aliases: dict[str, str]) -> str:
    return aliases.get(norm(work), norm(work))


def usage_basis(c: Row, work: Row, period: str, external: list[str]) -> Row:
    urls = sorted({m["url"] for m in c["rows"]} | set(external))
    domains = {
        urlsplit(u).hostname
        for u in urls
        if u.startswith("https://") and urlsplit(u).hostname
    }
    result: Row = dict(urls=urls, reason="", episodes=c["episodes"])
    calendar = [m for m in c["rows"] if m["source"] == "calendar"]
    if work["origin"] != "JP":
        result["reason"] = "制作归属待核"
    elif (
        calendar
        and any(m["ref"].split(":")[0] != str(work.get("tid")) for m in calendar)
        and not (work.get("part_source") and work["format"] == "MOVIE")
    ):
        result["reason"] = "来源作品编号不符"
    elif len(domains) < 2:
        result["reason"] = "用途仅有单一来源"
    elif c["episodes"]:
        year, part = period.split("-")
        months = {f"{year}-{m + 1:02d}" for m in range(12) if SEASONS[m // 3] == part}
        if any(work["aired"].get(str(i), "")[:7] not in months for i in c["episodes"]):
            result["reason"] = "播出集号缺失"
        else:
            result["method"] = "分集与来源交叉"
    elif premiere(work, period) and work["format"] == "MOVIE":
        result["method"] = "上映日期与署名交叉"
    elif (
        premiere(work, period)
        and c["role"] in ("OP", "ED")
        and not any(m["note"] for m in c["rows"])
        and any(m["source"] == "atlas" for m in c["rows"])
        and calendar
    ):
        result["method"] = "当季首播及双来源常规署名"
    else:
        result["reason"] = "缺当季分集或首播证据"
    return result


class Credits:
    def __init__(self, data: Row, comparisons: list[Row]) -> None:
        self.data = data
        self.aliases = data["aliases"]
        self.extra: dict[int, list[str]] = defaultdict(list)
        for item in comparisons:
            if len(item["review_signed"]) == 1:
                i = item["review_signed"][0]
                if self.same(data["candidates"][i], item["input"]):
                    self.extra[i].append(item["input"]["url"])
        self.candidates = data["candidates"]

    def same(self, a: Row, b: Row) -> bool:
        return (
            a["role"] == b["role"]
            and canonical(a["work"], self.aliases) == canonical(b["work"], self.aliases)
            and compact(a["title"]) == compact(b["title"])
            and credit_equal(a["artist"], b["artist"])
        )

    def usage(self, i: int) -> Row:
        c = self.candidates[i]
        return usage_basis(
            c, self.data["works"][c["wid"]], self.data["period"], self.extra[i]
        )

    def check(self, i: int, catalog: Catalog) -> Row:
        c = self.candidates[i]
        use = self.usage(i)
        r = catalog.check(c, [term(c)])
        return dict(
            line=i + 1,
            work=c["work"],
            title=c["title"],
            artist=c["artist"],
            role=c["role"],
            usage=use,
            recording=r,
            expected=r["isrc"] if not use["reason"] else "",
            reason=use["reason"] or r["reason"],
        )


def compilation_trials(uses: list[Row], catalog: Catalog) -> list[Row]:
    """Confirm album attribution using multiple distinct credited tracks."""
    albums: dict[str, Row] = {}
    ambiguous = set()
    for k, records in catalog.cache.items():
        if k.startswith("albums:"):
            for entry in records:
                if entry["id"] in albums and albums[entry["id"]] != entry:
                    ambiguous.add(entry["id"])
                albums[entry["id"]] = entry
    support: dict[tuple[str, str, str], dict[str, set[str]]] = defaultdict(
        lambda: defaultdict(set)
    )
    pools = []
    for use in uses:
        if use["blocked"] or use["album_evidence"] or len(norm(use["work"])) < 6:
            continue
        songs = catalog.cache.get(use["term"], [])
        linked = [s["id"] for s in songs if catalog.linked(use["artist"], s)]
        c: Row = dict(use, linked_ids=linked)
        pool = []
        for s in songs:
            aid = album_id(s)
            a = albums.get(aid)
            if (
                not a
                or aid in ambiguous
                or a["compilation"] is not True
                or a["name"] != s["albumName"]
                or not text(a["name"]).startswith(
                    text(c["work"]) + " " + text(c["artist"]) + " "
                )
                or compact(a["artist"]) != compact(s["artistName"])
                or compact(c["title"]) != compact(s["name"])
                or (
                    not credit_equal(c["artist"], s["artistName"])
                    and s["id"] not in linked
                )
                or EXCLUDED.search(a["name"])
            ):
                continue
            group = (aid, c["wid"], c["artist"])
            # Existing policy still rejects ISRC, duration or version conflicts.
            verified = dict(a, compilation_evidence=s["url"])
            trial = choose(c, songs, {aid: verified})
            if "song" not in trial or trial["song"]["isrc"] != s["isrc"]:
                continue
            support[group][s["isrc"]].add(compact(s["name"]))
            pool.append(group)
        if pool:
            pools.append((c, songs, pool))
    additions = []
    for c, songs, pool in pools:
        verified_albums = albums.copy()
        evidence = {}
        for group in pool:
            matches = support[group]
            if len(matches) < 2 or len(set.union(*matches.values())) < 2:
                continue
            aid = group[0]
            evidence[aid] = sorted(matches)
            verified_albums[aid] = dict(albums[aid], compilation_evidence=evidence[aid])
        if not evidence or "song" in choose(c, songs, albums):
            continue
        selected = choose(c, songs, verified_albums)
        if "song" in selected:
            additions.append(
                dict(line=c["line"], song=selected["song"], support=evidence)
            )
    return additions
