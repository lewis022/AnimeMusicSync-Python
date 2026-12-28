"""Conservative CN preview. No inferred artwork, no title-only approvals."""

import re
import unicodedata
from collections import defaultdict

from animemusicsync.matching.language import annotated, reading, timely
from animemusicsync.policy import Album, Candidate, Format, preferred
from animemusicsync.sources.season import Row

TV = re.compile(
    r"\s*[-(\[]?\s*TV[ ._-]*(?:size|サイズ)(?:[ ._-]*ver(?:sion)?\.?)?\s*[)\]]?\s*$",
    re.I,
)
EXCLUDED = re.compile(
    r"\b(?:live|remix|instrumental|karaoke|remaster(?:ed)?|acoustic|cover|off vocal|re-recorded|english ver\w*|chinese ver\w*)\b|现场|翻唱|伴奏|カラオケ|リマスター|再録",
    re.I,
)


def key(s: str) -> str:
    return "".join(unicodedata.normalize("NFKC", s).casefold().split())


def artist(s: str) -> str:
    s = re.sub(r"\(cv[:.]", "(", key(s))
    return re.sub(r"\)[、,&](?=.)", ")、", s)


def album_id(song: Row) -> str:
    m = re.fullmatch(
        r"https://music\.apple\.com/cn/album/[^/?]+/([0-9]+)\?i=([0-9]+)",
        song.get("url") or "",
    )
    return m[1] if m and m[2] == song["id"] else ""


def title_key(value: str) -> str:
    # Keep the featured performer and any version suffix.
    value = unicodedata.normalize("NFKC", value)
    return key(re.sub(r"\s*\(feat\.\s*([^()]+)\)$", r" feat. \1", value, flags=re.I))


def version(c: Row, s: Row) -> Format | None:
    name = unicodedata.normalize("NFKC", s.get("name") or "")
    if not c["title"] or EXCLUDED.search(name):
        return None
    base = TV.sub("", name)
    if c.get("language_period") and base == name and timely(c["language_period"], s):
        if name == c.get("paired_title") or (
            re.fullmatch("[A-Za-z ]{6,}", name) and key(name) == reading(c["title"])
        ):
            return Format.FULL
    localized = c.get("localized")
    if title_key(base) != title_key(c["title"]) and not (
        localized
        and c.get("credit_source")
        and base == localized["title"]
        and s.get("artistName") == localized["artist"]
    ):
        return None
    return Format.FULL if base == name else Format.TV_SIZE


def credit_hits(c: Row, hits: list[Row]) -> list[Row]:
    if not hits:
        return []
    # A TV cut or instrumental sometimes leads the results. Never switch artists.
    return [
        s
        for s in hits
        if s["artistName"] == hits[0]["artistName"] and version(c, s) is not None
    ]


def credit_keys(uses: list[Row], results: dict[str, list[Row]]) -> list[str]:
    ids: set[str] = set()
    names = set()
    for c in uses:
        if (
            c.get("catalog_artist")
            or c["blocked"]
            or not c["artist"]
            or re.search(r"[、()（）]", c["artist"])
        ):
            continue
        hits = credit_hits(c, results.get(c["term"], []))
        if not hits:
            continue
        if artist(c["artist"]) == artist(hits[0]["artistName"]):
            continue
        names.add("artist:" + c["artist"])
        ids.update(
            s["id"]
            for s in hits
            if version(c, s) is not None and s["artistName"] == hits[0]["artistName"]
        )
    ordered = sorted(ids)
    return [
        "songs:" + ",".join(ordered[i : i + 20]) for i in range(0, len(ids), 20)
    ] + sorted(names)


def enrich(uses: list[Row], results: dict[str, list[Row]]) -> list[Row]:
    links = {
        r["id"]: r
        for k in credit_keys(uses, results)
        if k.startswith("songs:")
        for r in results.get(k, [])
    }
    enriched = []
    for c in annotated(uses, results):
        artists = results.get("artist:" + c["artist"], [])
        hits = credit_hits(c, results.get(c["term"], []))
        if (
            not c["blocked"]
            and artists
            and hits
            and artists[0]["name"] == hits[0]["artistName"]
            and sum(a["name"] == artists[0]["name"] for a in artists) == 1
        ):
            top = artists[0]
            confirmed = [
                s["id"]
                for s in hits
                if s["id"] in links
                and links[s["id"]]["artist_id"] == top["id"]
                and links[s["id"]]["name"] == s["artistName"] == top["name"]
            ]
            if hits[0]["id"] in confirmed:
                c = dict(c, artist_match=top, linked_ids=confirmed)
        enriched.append(c)
    return enriched


def signed_by(c: Row, s: Row) -> bool:
    if (
        c.get("localized")
        and c.get("credit_source")
        and s.get("name") == c["localized"]["title"]
        and s.get("artistName") == c["localized"]["artist"]
    ):
        return True
    if c.get("catalog_artist"):
        return bool(
            c.get("credit_source") and c["catalog_artist"] == s.get("artistName")
        )
    return bool(
        c["artist"]
        and (
            artist(c["artist"]) == artist(s.get("artistName") or "")
            or s["id"] in c.get("linked_ids", [])
        )
    )


def batches(uses: list[Row], results: dict[str, list[Row]]) -> list[str]:
    ids = sorted(
        {
            album_id(s)
            for c in uses
            if not c["blocked"]
            for s in results.get(c["term"], [])
            if version(c, s) is not None and signed_by(c, s) and album_id(s)
        }
    )
    return ["albums:" + ",".join(ids[i : i + 20]) for i in range(0, len(ids), 20)]


def edition(song: Row, album: Row) -> Album | None:
    if (
        not album
        or not song.get("albumName")
        or album["name"] != song["albumName"]
        or EXCLUDED.search(album["name"])
    ):
        return None
    if album.get("cover_evidence"):
        return Album.ANIME_COVER
    if album.get("compilation_evidence"):
        return Album.VERIFIED_COMPILATION
    if album.get("compilation") is True or artist(album["artist"]) != artist(
        song["artistName"]
    ):
        return None
    if album["single"] is True or album["name"].endswith((" - Single", " - EP")):
        return Album.ORIGINAL_SINGLE
    if album["single"] is False:
        return Album.ARTIST_ALBUM
    return None


def valid(s: Row, fmt: Format) -> bool:
    ms = s.get("durationInMillis")
    return bool(
        s.get("playable")
        and album_id(s)
        and re.fullmatch("[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", s.get("isrc") or "")
        and isinstance(ms, int)
        and (120000 <= ms <= 900000 if fmt == Format.FULL else 15000 <= ms < 120000)
    )


def short_release(pool: list[Row], details: dict[str, Row]) -> bool:
    """Require the same master on a named single and a separate artist album."""
    singles = set()
    albums = set()
    for song in pool:
        ms = song.get("durationInMillis")
        if (
            not isinstance(ms, int)
            or not 105000 <= ms < 120000
            or not valid(song, Format.TV_SIZE)
        ):
            return False
        aid = album_id(song)
        album = details.get(aid, {})
        rank = edition(song, album)
        if rank == Album.ORIGINAL_SINGLE and key(album["name"]) == key(
            song["name"] + " - Single"
        ):
            singles.add(aid)
        if rank == Album.ARTIST_ALBUM and not re.search(
            r"tv|size|short|edit|ショート|サイズ", album["name"], re.I
        ):
            albums.add(aid)
    return bool(
        singles
        and albums
        and len({s["isrc"] for s in pool}) == 1
        and len({artist(s["artistName"]) for s in pool}) == 1
        and max(s["durationInMillis"] for s in pool)
        - min(s["durationInMillis"] for s in pool)
        <= 1500
    )


def choose(c: Row, hits: list[Row], details: dict[str, Row]) -> Row:
    same = [s for s in hits if version(c, s) is not None]
    if not same:
        return dict(status="未匹配", reason="没有同名版本" if hits else "检索为空")
    signed = [s for s in same if signed_by(c, s)]
    if not signed:
        return dict(status="存疑", reason="署名或译名未核")
    full = [s for s in signed if version(c, s) == Format.FULL]
    if not full and (
        len(hits) >= 25 or any(version(c, s) == Format.FULL for s in same)
    ):
        return dict(status="存疑", reason="无法排除完整版")
    pool = full or signed
    fmt = Format.FULL if full else Format.TV_SIZE
    if any(not valid(s, fmt) for s in pool) and not (
        full and short_release(pool, details)
    ):
        return dict(status="存疑", reason="时长、可用性或标识待核")
    lengths = [s["durationInMillis"] for s in pool]
    if len({s["isrc"] for s in pool}) != 1 or max(lengths) - min(lengths) > 3000:
        return dict(status="存疑", reason="录音标识或时长冲突")
    options = []
    for s in pool:
        album = details.get(album_id(s), {})
        rank = edition(s, album)
        if rank is not None:
            options.append(Candidate(s["id"], "cn", fmt, rank, True))
    pick = preferred(options)
    if not pick:
        return dict(status="存疑", reason="专辑归属或版本待核")
    # For equally ranked releases prefer the earliest documented issue.
    eligible = {o.catalog_id for o in options if o.album == pick.album}
    best = min(
        (s for s in pool if s["id"] in eligible),
        key=lambda s: (details[album_id(s)].get("date") or "9999", s["id"]),
    )
    return dict(status="预选", reason=pick.album.name, version=fmt.name, song=best)


def resolve(
    uses: list[Row], results: dict[str, list[Row]], failed: set[str]
) -> tuple[list[Row], list[Row]]:
    details = {
        a["id"]: a for batch in batches(uses, results) for a in results.get(batch, [])
    }
    rows = []
    groups: dict[str, list[Row]] = defaultdict(list)
    for c in uses:
        term = c["term"]
        if c["blocked"]:
            outcome = dict(status="隔离", reason=c["blocked"])
        elif c.get("unreleased_evidence") and results.get(term) == []:
            outcome = dict(status="未发行", reason=c["unreleased_evidence"])
        elif term not in results:
            outcome = dict(status="读取失败" if term in failed else "待检索", reason="")
        else:
            verified = details.copy()
            for fact in c.get("album_evidence", []):
                if fact["id"] in verified:
                    verified[fact["id"]] = {
                        **verified[fact["id"]],
                        fact["kind"]: fact["url"],
                    }
            outcome = choose(c, results[term], verified)
        row = {**c, **outcome}
        if outcome["status"] == "存疑":
            row["alternatives"] = [
                {
                    k: s.get(k)
                    for k in (
                        "id",
                        "artistName",
                        "name",
                        "albumName",
                        "isrc",
                        "durationInMillis",
                    )
                }
                for s in results[term]
                if version(c, s) is not None
            ]
        rows.append(row)
        if "song" in row:
            groups[row["song"]["isrc"]].append(row)
    tracks = []
    for group in groups.values():
        lengths = [x["song"]["durationInMillis"] for x in group]
        if (
            len({(key(x["title"]), artist(x["artist"]), x["version"]) for x in group})
            != 1
            or max(lengths) - min(lengths) > 3000
        ):
            for x in group:
                x.pop("song")
                x.pop("version")
                x.update(status="存疑", reason="跨用途录音冲突")
            continue
        best = min(
            group,
            key=lambda x: (
                Album[x["reason"]].value,
                details[album_id(x["song"])].get("date") or "9999",
                x["song"]["id"],
            ),
        )
        for x in group:
            x.update(song=best["song"], reason=best["reason"])
        tracks.append(
            dict(
                song=best["song"],
                version=best["version"],
                album=details[album_id(best["song"])],
                lines=[x["line"] for x in group],
            )
        )
    return rows, tracks
