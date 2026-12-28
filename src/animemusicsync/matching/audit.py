"""Seasonal evaluation. Unknown evidence never becomes a negative or a hit."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from animemusicsync.sources.freeze import digest, read_frozen
from animemusicsync.sources.season import Row, encode, norm


def identity(row: Row) -> tuple[str, ...]:
    return tuple(norm(row[k]) for k in ("work", "role", "title", "artist"))


def category(row: Row, notes: list[str]) -> str:
    if row["role"] == "IN":
        return "插曲"
    if row["role"] not in ("OP", "ED"):
        return "其他"
    if any(
        re.fullmatch(r"[#＃]\d+", s.strip()) or re.search("特殊|特別|スペシャル", s)
        for s in notes
    ):
        return "特殊"
    return "常规"


def frame(folder: Path, plan: Row, known: bool) -> list[Row]:
    draft = read_frozen(folder)
    records = json.loads((folder / "comparison.json").read_bytes())
    summary = json.loads((folder / "summary.json").read_bytes())
    if digest(encode([x["input"] for x in records])) != summary["holdout_sha256"]:
        raise ValueError("对照数据变化")
    refs: dict[tuple[str, ...], Row] = {}
    for x in records:
        h = x["input"]
        if (
            h["role"] not in ("OP", "ED", "IN")
            or not norm(h["title"])
            or not norm(h["artist"])
        ):
            continue
        k = identity(h)
        row = refs.setdefault(
            k,
            dict(
                work=h["work"],
                role=h["role"],
                title=h["title"],
                artist=h["artist"],
                sources=[],
                notes=[],
                labels=[],
            ),
        )
        row["sources"].append(h["url"])
        row["labels"].append(h.get("label", ""))
    for c in draft["candidates"]:
        k = identity(c)
        notes = [m["note"] for m in c["rows"]]
        if category(c, notes) in ("特殊", "插曲"):
            row = refs.setdefault(
                k,
                dict(
                    work=c["work"],
                    role=c["role"],
                    title=c["title"],
                    artist=c["artist"],
                    sources=[],
                    notes=[],
                    labels=[],
                ),
            )
            row["notes"].extend(notes)
    groups: dict[str, list[Row]] = defaultdict(list)
    for k, r in refs.items():
        r["group"] = category(r, r["notes"] + r["labels"])
        r["rank"] = digest(encode([plan["seed"], draft["period"], k]))
        groups[r["group"]].append(r)
    return [
        r
        for group, n in plan["quota"].items()
        for r in sorted(groups[group], key=lambda r: r["rank"])[: None if known else n]
    ]


def text(s: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def reference(r: Row, hits: list[Row]) -> tuple[str, str]:
    exact = [
        s
        for s in hits
        if text(s["name"]) == text(r["title"])
        and text(s["artistName"]) == text(r["artist"])
    ]
    if not exact:
        return "", "国区无精确同署名证据"
    ids = set()
    lengths = []
    for s in exact:
        if not (
            s.get("playable")
            and s.get("albumName")
            and s.get("releaseDate")
            and re.fullmatch("[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", s.get("isrc") or "")
            and 120000 <= (s.get("durationInMillis") or 0) <= 900000
            and (s.get("url") or "").startswith("https://music.apple.com/cn/album/")
        ):
            return "", "国区版本资料不足"
        if re.search(
            r"live\b|remaster|remix|instrumental|karaoke|现场|伴奏|カラオケ|再録",
            s["albumName"],
            re.I,
        ):
            return "", "国区版本存疑"
        ids.add(s["isrc"])
        lengths.append(s["durationInMillis"])
    if len(ids) != 1 or max(lengths) - min(lengths) > 3000:
        return "", "国区多录音待核"
    return ids.pop(), ""


def judge(r: Row, draft: Row, hits: list[Row]) -> tuple[str, str]:
    matches = [c for c in draft["candidates"] if identity(c) == identity(r)]
    for c in matches:
        work = draft["works"][c["wid"]]
        calendar = any(
            m["source"] == "calendar"
            and m["ref"].split(":")[0] == str(work.get("tid"))
            and m.get("hits")
            for m in c["rows"]
        )
        atlas = any(m["source"] == "atlas" for m in c["rows"])
        if calendar and (r["sources"] or atlas) and work["origin"] == "JP":
            return reference(r, hits)
    return "", "用途或当季分集未独立确认"


def corroborate(r: Row, draft: Row, hits: list[Row], proof: Row) -> tuple[str, str]:
    """Second assessment. References do not depend on selection or search rank."""
    matches = [c for c in draft["candidates"] if identity(c) == identity(r)]
    if proof:
        if (
            proof["role"] != r["role"]
            or proof["title"] != r["title"]
            or not proof["usage"].startswith("https://")
        ):
            raise ValueError("补查证据不符")
        if proof.get("episode") and not any(
            proof["episode"] in c["episodes"] for c in matches
        ):
            raise ValueError("补查分集不符")
        if proof.get("album") and not any(
            s["albumName"] == proof["album"] and f"/{proof['album_id']}?i=" in s["url"]
            for s in hits
        ):
            raise ValueError("补查专辑不符")
        return reference(dict(r, artist=proof.get("artist_alias", r["artist"])), hits)
    # Two separately published lists + a domestic premiere in this quarter.
    # Does not require this song to have been extracted in the draft.
    if r["group"] == "常规" and len(set(r["sources"])) >= 2:
        works = [
            w for w in draft["works"].values() if norm(w["name"]) == norm(r["work"])
        ]
        if (
            len(works) == 1
            and works[0]["origin"] == "JP"
            and works[0]["format"] in ("TV", "ONA", "TV_SHORT")
        ):
            start = works[0]["start"]
            year, season = draft["period"].split("-")
            month = int(start.get("month") or 0)
            if (
                str(start.get("year")) == year
                and month
                and ("winter", "spring", "summer", "fall")[(month - 1) // 3] == season
            ):
                return reference(r, hits)
    return judge(r, draft, hits)


def ratio(ok: int, total: int) -> Row:
    return {
        "hit": ok,
        "denominator": total,
        "rate": round(ok / total, 4) if total else None,
    }


def score(
    sample: list[Row],
    draft: Row,
    rows: list[Row],
    tracks: list[Row],
    results: dict[str, list[Row]],
    proofs: Row | None = None,
) -> Row:
    cases = []
    verdicts: dict[str, set[bool]] = defaultdict(set)
    for r in sample:
        term = f"{r['title']} {r['artist']}".strip()
        proof = (proofs or {}).get(r["rank"][:16], {})
        hits = results.get(term, [])
        isrc, reason = (
            judge(r, draft, hits)
            if proofs is None
            else corroborate(r, draft, hits, proof)
        )
        if proof:
            r = dict(r, evidence=proof)
        selected = [
            c["song"]["isrc"]
            for c in rows
            if identity(c) == identity(r) and "song" in c
        ]
        if isrc:
            for candidate in selected:
                verdicts[candidate].add(candidate == isrc)
        cases.append(
            dict(
                r,
                expected=isrc,
                selected=selected,
                reason=reason,
                hit=isrc in selected if isrc else None,
            )
        )
    recall = {}
    for group in ("常规", "特殊", "插曲"):
        subset = [x for x in cases if x["group"] == group]
        known = [x for x in subset if x["expected"]]
        recall[group] = dict(
            ratio(sum(bool(x["hit"]) for x in known), len(known)),
            sample=len(subset),
            unresolved=len(subset) - len(known),
            recordings=len({x["expected"] for x in known}),
            works=len({x["work"] for x in known}),
        )
    passed = sum(v == {True} for v in verdicts.values())
    failed = sum(v == {False} for v in verdicts.values())
    return dict(
        precision=dict(
            ratio(passed, passed + failed),
            selected=len(tracks),
            unresolved=len(tracks) - passed - failed,
        ),
        recall=recall,
        unknown=dict(Counter(c["reason"] for c in cases if c["reason"])),
        unavailable_confirmed=0,
        cases=cases,
    )


def season_name(name: str) -> str:
    value = norm(name)
    for numeral, n in (("壱", 1), ("弐", 2), ("参", 3)):
        value = (
            value.removesuffix(f"{n}期")
            if value.endswith(f"{numeral}ノ章{n}期")
            else value
        )
    return re.sub(r"(\d+)(?:期|シリーズ)$", r"\1期", value)


def alias_agreement(use: Row, comparison: list[Row]) -> bool:
    """A single, independently signed row plus only spelling variants."""
    if use.get("blocked") != "对照差异":
        return False
    i = use["line"] - 1
    mismatches = [
        x
        for x in comparison
        if not x["review_signed"]
        and i in x["review_indices"] + x["other_title_indices"]
    ]

    def compatible(item: Row) -> bool:
        other = item["input"]
        if season_name(other["work"]) != season_name(use["work"]) or norm(
            other["title"]
        ) != norm(use["title"]):
            return False
        if item["other_title_indices"] == [i] and not item["review_indices"]:
            return text(other["artist"]) == text(use["artist"]) and (
                other["role"] == use["role"]
                or (
                    other["role"] == "THEME"
                    and use["role"] in ("OP", "ED")
                    and len(set(use.get("references", []))) >= 2
                )
            )
        # A kana reading attached to a Latin credit, corroborated by two source pages.
        if (
            item["review_indices"] != [i]
            or item["other_title_indices"]
            or len(set(use.get("references", []))) < 2
        ):
            return False
        return bool(
            other["role"] == use["role"]
            and re.fullmatch("[a-zA-Z0-9 ]+", use["artist"])
            and re.fullmatch(
                re.escape(use["artist"]) + r"\([ァ-ヴー・]+\)",
                unicodedata.normalize("NFKC", other["artist"]),
            )
        )

    return (
        any(i in x["review_signed"] for x in comparison)
        and bool(mismatches)
        and all(compatible(x) for x in mismatches)
    )


def corroborated_variant(use: Row, comparison: list[Row]) -> bool:
    """Require an exact signed anchor and account for every conflicting row."""
    if (
        use["blocked"] != "对照差异"
        or use["role"] not in ("OP", "ED")
        or not use["artist"]
    ):
        return False
    i = use["line"] - 1

    def compact(s: str) -> str:
        return text(s).replace(" ", "")

    def same(r: Row) -> bool:
        return (
            r["role"] == use["role"]
            and compact(r["title"]) == compact(use["title"])
            and compact(r["artist"]) == compact(use["artist"])
        )

    if not any(x["review_signed"] == [i] and same(x["input"]) for x in comparison):
        return False
    base = compact(use["work"])
    conflicts = [
        x
        for x in comparison
        if not x["review_signed"]
        and i in x["review_indices"] + x["other_title_indices"]
    ]
    for x in conflicts:
        r = x["input"]
        name = compact(r["work"])
        if x["review_indices"] or x["other_title_indices"] != [i] or not same(r):
            return False
        if name == base + "第1クール" and "クール" not in base:
            continue
        if len(name) >= 6 and base.startswith(name + "~") and base.endswith("~"):
            continue
        # Identical cour, with an explicit season number added before it.
        parts = re.fullmatch(r"(.+?)(第[1-9]クール)", base)
        if (
            parts
            and not re.search(r"期|season|シリーズ", parts[1])
            and re.fullmatch(
                re.escape(parts[1]) + r"第?[1-9]期" + re.escape(parts[2]), name
            )
        ):
            continue
        return False
    return bool(conflicts)


def aligned_sources(use: Row, comparison: list[Row]) -> bool:
    """Two primary sources and a full external credit. A contradiction still vetoes."""
    from urllib.parse import urlsplit

    if (
        use["blocked"] != "对照差异"
        or use["role"] not in ("OP", "ED", "IN")
        or not use["artist"]
    ):
        return False
    if not {"cal.syoboi.jp", "oto-atlas.com"} <= {
        urlsplit(url).hostname for url in use.get("references", [])
    }:
        return False

    def cast(value: str) -> str:
        value = re.sub(r"\((?:cv[.:]|歌:)\s*", "(", text(value))
        return re.sub(r"\)\s*[、,&]?\s*(?=[^、,&()])", ")、", value)

    def work(value: str) -> str:
        v = text(value)
        v = re.sub(r"\([ァ-ヴー・ ]+\)$", "", v)
        v = re.sub(r"第?(\d+)シーズン$", r"\1期", v)
        return norm(
            "".join(c for c in unicodedata.normalize("NFD", v) if c != "\u0301")
        )

    i = use["line"] - 1
    full = cast(use["artist"])
    base = work(use["work"])
    anchor = False
    differences = 0
    for item in comparison:
        if i not in item["review_indices"] + item["other_title_indices"]:
            continue
        r = item["input"]
        exact = work(r["work"]) == base
        if (
            item["review_signed"] == [i]
            and exact
            and r["role"] == use["role"]
            and cast(r["artist"]) == full
        ):
            anchor = True
            continue
        if (
            item["review_signed"]
            or item["review_indices"] + item["other_title_indices"] != [i]
            or r["role"] != use["role"]
            or text(r["title"]) != text(use["title"])
        ):
            return False
        differences += 1
        if exact and cast(r["artist"]) == full:
            anchor = True
            continue
        # Character names alone cannot establish the actor's identity.
        if (
            exact
            and "(" in full
            and re.sub(r"\([^()]+\)", "", full)
            == re.sub(r"[&,]", "、", text(r["artist"]))
        ):
            continue
        if cast(r["artist"]) != full:
            return False
        a = text(use["work"])
        b = text(r["work"])
        if (
            re.fullmatch(r"[^ ]{4,} [a-z ]{8,}", a)
            and b == a.split(" ")[0] + " 第1クール"
        ):
            continue
        if re.sub(r"~[^~]+~", "", a).split() == b.split() and "~" in a:
            continue
        if re.fullmatch(r".{3,} [1-9]期 .+編", b) and re.sub(r" [1-9]期 ", " ", b) == a:
            continue
        return False
    return anchor and differences > 0
