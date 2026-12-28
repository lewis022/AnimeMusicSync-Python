"""Build usage candidates from public text; no recording identity inferred."""

import re
from collections import defaultdict

from .season import SEASONS, Row, norm


def episodes(note: str, aired: set[int]) -> list[int] | None:
    if not note or not aired:
        return None
    found = set[int]()
    unknown = False
    for token in re.split("[、,]", note):
        m = re.fullmatch(r"#?(\d+)(?:[～〜-]#?(\d*))?", token.strip())
        if not m:
            unknown = True
            continue
        start = int(m[1])
        end = start if m[2] is None else int(m[2] or max(aired))
        if m[2] and end < start:
            return None
        found.update(n for n in aired if start <= n <= end)
    return sorted(found) if found or not unknown else None


def parse(comment: str, *, legacy: bool = False) -> list[Row]:
    if not legacy:
        comment = comment.replace("｢", "「").replace("｣", "」")
    result = []
    for section in re.split(r"(?m)^\*", comment):
        match = re.match(
            r"(オープニング|エンディング|挿入歌|劇中歌|主題歌|挿入曲)(?:テーマ|主題歌)?(\d*)\s*[「『](.*?)[」』]",
            section,
        )
        if not match:
            continue
        role = {"オープニング": "OP", "エンディング": "ED", "主題歌": "THEME"}.get(
            match[1], "IN"
        )
        note = re.search(r"使用話数:([^\n\r]+)", section)
        singers = re.findall(
            r"(?m)^:[^:\r\n]*?(?:歌|歌唱|ボーカル|アーティスト)(?:[(（]([^）)]+)[）)])?:([^\n\r]+)",
            section,
        )
        for special, artist in singers or [("", "")]:
            row = dict(
                role=role,
                title=match[3],
                artist=artist.strip(),
                note=special or (note[1].strip() if note else ""),
                seq=int(match[2] or 1),
            )
            result.append(row)
            for ep, alt in re.findall(
                r"(#[\d、#～]+)は(?:オープニング(?:テーマ)?なし、)?(エンディング|挿入歌)(?:テーマ)?として使用",
                section,
            ):
                result.append(
                    dict(
                        row,
                        role="ED" if alt == "エンディング" else "IN",
                        note=ep,
                        alternate=True,
                    )
                )
    return result


def make_draft(data: Row, rules: Row, *, legacy: bool = False) -> Row:
    period = data["period"]
    y, season = period.split("-")
    start = int(y) * 12 + SEASONS.index(season) * 3 + 1
    works: dict[str, Row] = {}
    evidence: list[Row] = []
    ignored = []
    aliases = {norm(k): norm(v) for k, v in rules["aliases"].items()}

    def key(s: str) -> str:
        return aliases.get(norm(s), norm(s))

    if period != rules["period"]:
        raise ValueError("季度补证不符")
    for m in data["media"]:
        name = m["title"]["native"] or ""
        when = m["startDate"]
        first = (when["year"] or 0) * 12 + (when["month"] or 0)
        reason = rules["exclude_media"].get(str(m["id"]), "")
        if m["countryOfOrigin"] != "JP":
            reason = "产地标记 " + str(m["countryOfOrigin"])
        if m["format"] == "MOVIE" and not start <= first < start + 3:
            reason = "上映日期在季外"
        if reason or not name:
            ignored.append(dict(name=name, reason=reason or "缺原名", media=m))
            continue
        wid = "a" + str(m["id"])
        works[wid] = dict(
            name=name,
            format=m["format"],
            origin=m["countryOfOrigin"],
            start=when,
            url="https://anilist.co/anime/" + wid[1:],
            aired={},
            current=True,
        )
    by_name = {key(w["name"]): wid for wid, w in works.items()}
    for t in data["titles"]:
        tid = t["TID"]
        name = t["Title"]
        first = int(t["FirstYear"] or 0) * 12 + int(t["FirstMonth"] or 0)
        end = int(t["FirstEndYear"] or 0) * 12 + int(t["FirstEndMonth"] or 12)
        if tid in rules["extra_dates"] and not t["Title"]:
            raise ValueError("补证缺作品")
        if tid in rules["exclude_calendar"]:
            ignored.append(
                dict(name=name, tid=tid, reason=rules["exclude_calendar"][tid])
            )
            continue
        movie_links = rules["parts"].get(tid, {})
        if t["Cat"] not in ("1", "10", "8") or not first:
            continue
        wid = by_name.get(key(name), "")
        if t["Cat"] == "8" and not (movie_links or wid):
            continue
        if (
            not wid
            and not movie_links
            and (first >= start + 3 or (t["FirstEndYear"] and end < start))
        ):
            ignored.append(dict(name=name, tid=tid, reason="首轮播出区间在季外"))
            continue
        channels = data["schedule"].get(tid, {})
        channel = max(
            channels,
            key=lambda c: (len(channels[c]), max(map(int, channels[c])), c),
            default="",
        )
        if not movie_links:
            if not wid:
                wid = "s" + tid
                works[wid] = dict(
                    name=name,
                    format="TV/网络",
                    origin="待核",
                    current=start <= first < start + 3,
                    start={"year": t["FirstYear"], "month": t["FirstMonth"]},
                )
                by_name[key(name)] = wid
            works[wid].update(
                tid=tid,
                channel=channel,
                aired={str(k): v for k, v in channels.get(channel, {}).items()},
                calendar="https://cal.syoboi.jp/tid/" + tid,
            )
            if tid in rules["extra_dates"]:
                works[wid]["aired"].update(rules["extra_dates"][tid]["episodes"])
                works[wid]["additional"] = rules["extra_dates"][tid]
            if tid in rules["origins"]:
                works[wid]["origin"] = "JP"
                works[wid]["url"] = "https://anilist.co/anime/" + str(
                    rules["origins"][tid]
                )
        for idx, c in enumerate(parse(t["Comment"], legacy=legacy)):
            target = movie_links.get(str(c["seq"])) if movie_links else wid
            if target not in works:
                continue
            if movie_links:
                works[target]["part_source"] = rules["parts_sources"][tid]
            evidence.append(
                dict(
                    c,
                    wid=target,
                    source="calendar",
                    ref=f"{tid}:{idx}",
                    url="https://cal.syoboi.jp/tid/" + tid,
                )
            )
    for mid, url in rules["movie_dates"].items():
        works[mid]["release_source"] = url
    for mid, dates in rules.get("web_episodes", {}).items():
        works[mid]["aired"].update(dates)
    for idx, c in enumerate(data["atlas"]):
        matched = by_name.get(key(c["work"]), "")
        if not matched:
            possible = {
                e["wid"]
                for e in evidence
                if e["role"] == c["role"]
                and norm(e["title"]) == norm(c["title"])
                and norm(e["artist"]) == norm(c["artist"])
                and e["note"]
                and e["note"] == c["note"]
                and works[e["wid"]].get("part_source")
                and norm(c["work"]).removeprefix("劇場版")
                in norm(works[e["wid"]]["name"])
            }
            if len(possible) == 1:
                matched = next(iter(possible))
        evidence.append(dict(c, wid=matched, source="atlas", ref=f"atlas:{idx}"))
    for idx, c in enumerate(rules["supplement"]):
        if c["wid"] not in works:
            raise ValueError("补证作品不存在")
        evidence.append(
            dict(c, source="supplement", ref=f"extra:{idx}", note=c.get("note", ""))
        )
    grouped: dict[tuple[str, str, str], list[Row]] = defaultdict(list)
    issues = []
    for r in evidence:
        if not r["wid"] or not norm(r["title"]):
            issues.append(dict(reason="作品或曲名待核", rows=[r]))
            continue
        grouped[r["wid"], r["role"], norm(r["title"])].append(r)
    candidates = []
    for (wid, role, _), rows in grouped.items():
        work = works[wid]
        aired = set(map(int, work["aired"]))
        artists: dict[str, list[Row]] = defaultdict(list)
        for r in rows:
            r["hits"] = episodes(r["note"], aired)
            artists[norm(r["artist"])].append(r)
        if len(artists) > 1 and "" in artists:
            issues.append(dict(reason="署名缺失", rows=artists.pop("")))
        for artist, group in artists.items():
            hits = {n for r in group for n in (r["hits"] or [])}
            misses = any(r["hits"] == [] for r in group)
            label = ""
            if not artist or artist in ("なし", "不明", "instrumental"):
                label = "缺演唱或器乐"
            elif misses:
                label = "分集冲突" if hits else "分集在季外"
            elif len(artists) > 1 and not all(v["hits"] for v in group):
                label = "同名异署待核"
            elif len(artists) > 1 and any(
                hits.intersection(v["hits"] or [])
                for a, g in artists.items()
                if a != artist
                for v in g
            ):
                label = "同集署名冲突"
            elif (
                not hits
                and work["format"] != "MOVIE"
                and (not work["current"] or any(r["note"] for r in group))
            ):
                label = "分集待核"
            elif (
                not hits
                and work["format"] != "MOVIE"
                and not any(r["source"] in ("atlas", "supplement") for r in group)
                and len(aired) > 0
                and min(aired) > 1
            ):
                label = "续播待核"
            if not label and work["origin"] != "JP":
                label = "制作归属待核"
            if label:
                issues.append(dict(reason=label, rows=group))
                continue
            candidates.append(
                dict(
                    wid=wid,
                    work=work["name"],
                    role=role,
                    title=group[0]["title"],
                    artist=group[0]["artist"],
                    episodes=sorted(hits),
                    basis="分集"
                    if hits
                    else "上映日期"
                    if work["format"] == "MOVIE"
                    else "季度资料",
                    rows=group,
                )
            )
    return dict(
        period=period,
        works=works,
        candidates=candidates,
        issues=issues,
        excluded=ignored,
        weeks=data["weeks"],
        aliases=aliases,
        raw=len(evidence),
    )


def additional_roles(data: Row, review: Row) -> None:
    """Append explicitly credited secondary uses without changing frozen line numbers."""
    by_tid = {t["TID"]: t["Comment"] for t in data["titles"]}
    originals = list(review["candidates"])
    for c in originals:
        if c["role"] not in ("OP", "ED") or not c["artist"]:
            continue
        work = review["works"][c["wid"]]
        tid = work.get("tid")
        if not tid or tid not in by_tid or work["origin"] != "JP":
            continue
        cal = [
            r
            for r in c["rows"]
            if r["source"] == "calendar"
            and r["ref"].split(":")[0] == tid
            and not r.get("alternate")
        ]
        if len(cal) != 1:
            continue
        aired = set(map(int, work["aired"]))
        if not aired:
            continue
        for role, notes in secondary(by_tid[tid], c).items():
            used = sorted(notes & aired)
            if not used:
                continue
            if any(
                x["wid"] == c["wid"]
                and x["role"] == role
                and (
                    norm(x["title"]) == norm(c["title"])
                    or (role == "ED" and set(used).intersection(x["episodes"]))
                )
                for x in originals
            ):
                continue
            row = dict(
                cal[0],
                alternate=True,
                role=role,
                note="、".join(f"#{e}" for e in used),
                hits=used,
            )
            review["candidates"].append(
                dict(c, role=role, episodes=used, basis="分集", rows=[row])
            )


def secondary(comment: str, c: Row) -> dict[str, set[int]]:
    result: dict[str, set[int]] = defaultdict(set)
    for section in re.split(r"(?m)^\*", comment):
        rows = parse("*" + section)
        primary = [r for r in rows if not r.get("alternate")]
        if len(primary) != 1:
            continue
        if any(primary[0][k] != c[k] for k in ("artist", "title", "role")):
            continue
        for match in re.finditer(
            r"(#\d+(?:、#\d+)*)は(?:オープニング(?:テーマ)?なし、)?(オープニング映像を)?(?:(#\d+)の)?(エンディング|挿入歌)(?:テーマ)?として(も?)使用(?=、|。|\s|$)",
            section,
        ):
            eps, video, explicit, role, also = match.groups()
            if not (video or also) or (
                video and (c["role"] != "OP" or role != "エンディング")
            ):
                continue
            numbers = {int(n[1:]) for n in eps.split("、")}
            if explicit:
                numbers.intersection_update([int(explicit[1:])])
            result["ED" if role == "エンディング" else "IN"].update(numbers)
    return result
