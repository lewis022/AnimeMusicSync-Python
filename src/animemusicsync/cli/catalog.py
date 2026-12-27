"""Offline by default. Use --live explicitly to continue the saved CN queue."""

import argparse
import json
import sqlite3
from collections import Counter
from contextlib import closing
from functools import partial
from pathlib import Path
from time import monotonic

from animemusicsync.apple_music.existing import cn_headers, isolate_desktop
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.quarter import write_table
from animemusicsync.matching.catalog import (
    albums,
    cache,
    collect,
    credits,
    fill_albums,
    inputs,
    saved,
    search,
)
from animemusicsync.matching.crosscheck import Catalog, compilation_trials
from animemusicsync.matching.recordings import (
    album_id,
    batches,
    credit_keys,
    enrich,
    resolve,
)
from animemusicsync.sources.freeze import digest
from animemusicsync.sources.season import Row, encode


def supplement(
    uses: list[Row], result: dict[str, list[Row]], failed: set[str], eligible: set[int]
) -> tuple[list[Row], list[Row]]:
    """Only add corroborated recordings. Re-run all version and cross-use guards."""
    rows, tracks = resolve(uses, result, failed)
    if not eligible:
        return rows, tracks
    existing = {t["song"]["isrc"] for t in tracks}
    available = [u for u in uses if u["line"] in eligible]
    facts = {
        t["line"]: t
        for t in compilation_trials(available, Catalog(result))
        if t["song"]["isrc"] not in existing
    }
    if not facts:
        return rows, tracks
    updated = []
    for use, row in zip(uses, rows, strict=True):
        fact = facts.get(use["line"])
        if not fact or row["reason"] != "专辑归属或版本待核":
            updated.append(use)
            continue
        song = fact["song"]
        aid = album_id(song)
        updated.append(
            dict(
                use,
                album_evidence=[
                    dict(
                        id=aid,
                        kind="compilation_evidence",
                        url=song["url"],
                        support=fact["support"][aid],
                    )
                ],
            )
        )
    checked, merged = resolve(updated, result, failed)
    for old, new in zip(rows, checked, strict=True):
        if "song" in old and new.get("song") != old["song"]:
            raise ValueError("合辑补选改变已有录音")
        if (
            "song" not in old
            and "song" in new
            and new["song"] != facts[new["line"]]["song"]
        ):
            raise ValueError("合辑证据与录音不符")
    return checked, merged


def run(
    db: sqlite3.Connection,
    uses: list[Row],
    live: bool,
    limit: int | None,
    *,
    extra_terms: tuple[str, ...] = (),
    corroborated: set[int] | None = None,
    session_headers: dict[str, str] | None = None,
) -> tuple[Row, list[Row], list[Row]]:
    terms = list(dict.fromkeys(c["term"] for c in uses if not c["blocked"]))
    terms.extend(t for t in dict.fromkeys(extra_terms) if t not in terms)
    error = ""
    if live:
        headers: dict[str, str] = session_headers or {}
        try:
            for phase, fetch in enumerate((search, credits, albums)):
                current = saved(db)
                if phase == 0:
                    queue = terms
                elif phase == 1:
                    queue = credit_keys(uses, current)
                else:
                    queue = batches(enrich(uses, current), current)
                pending = [t for t in queue if t not in current][:limit]
                if pending:
                    if not headers:
                        isolate_desktop(Path.home())
                        headers = cn_headers()

                    if phase == 2:
                        fill_albums(db, pending, headers)
                    else:
                        collect(db, pending, partial(fetch, headers=headers))
                    if limit is not None:
                        limit -= len(pending)
                        if not limit:
                            break
        except Stop as e:
            error = str(e)
    result = saved(db)
    checks = credit_keys(uses, result)
    uses = enrich(uses, result)
    keys = batches(uses, result)
    scope = set(terms + checks + keys)
    stats = {
        k: (status, seconds, attempts)
        for k, status, seconds, attempts in db.execute(
            "select term,status,seconds,attempts from cn"
        )
        if k in scope
    }
    failed = {k: v[0] for k, v in stats.items() if v[0] != "ok"}
    rows, tracks = supplement(uses, result, set(failed), corroborated or set())
    summary: Row = dict(
        region="cn",
        queries=len(terms),
        searched=sum(t in result for t in terms),
        empty=sum(result.get(t) == [] for t in terms),
        credit_queries=len(checks),
        credit_done=sum(k in result for k in checks),
        album_batches=len(keys),
        album_batches_done=sum(k in result for k in keys),
        failures=failed,
        pending=sorted(scope - result.keys()),
        attempts=sum(v[2] for v in stats.values()),
        response_seconds=round(sum(v[1] for v in stats.values()), 3),
        interval_seconds=1.2,
        usages=dict(Counter(r["status"] for r in rows)),
        reasons=dict(Counter(r["reason"] for r in rows)),
        works=len({r["wid"] for r in rows}),
        selected_works=len({r["wid"] for r in rows if "song" in r}),
        recordings=len(tracks),
        versions=dict(Counter(t["version"] for t in tracks)),
        unreleased=[r["line"] for r in rows if r["status"] == "未发行"],
        linked_usages=sum("artist_match" in r and "song" in r for r in rows),
        selected_roles=dict(Counter(r["role"] for r in rows if "song" in r)),
        request_budget_seconds=round(sum(v[1] + v[2] * 1.2 for v in stats.values()), 3),
        limits=[
            "国区单词组前 25 条，空结果不证明未发行。未发行仅记有独立证据者。",
            "预选只看元数据，不推定封面或试听可用性。尚未独立核准准确率和召回率。",
        ],
    )
    if error:
        summary["stop"] = error
    return summary, rows, tracks


def export(
    folder: Path, output: Path, summary: Row, rows: list[Row], tracks: list[Row]
) -> None:
    output.mkdir(parents=True, exist_ok=True)
    summary["period"] = json.loads((folder / "review.json").read_bytes())["period"]
    summary["sources"] = {
        k: digest((folder / k).read_bytes()) for k in ("review.json", "comparison.json")
    }
    for name, value in [("summary", summary), ("tracks", tracks), ("usages", rows)]:
        (output / (name + ".json")).write_bytes(encode(value))
    table = [
        [
            "用途行",
            "作品",
            "用途",
            "曲名",
            "演唱",
            "结果",
            "依据",
            "版本",
            "国区编号",
            "ISRC",
            "毫秒",
            "专辑",
            "链接",
        ]
    ]
    for r in rows:
        song = r.get("song", {})
        table.append(
            [
                str(r.get(k, ""))
                for k in (
                    "line",
                    "work",
                    "role",
                    "title",
                    "artist",
                    "status",
                    "reason",
                    "version",
                )
            ]
            + [
                str(song.get(k, ""))
                for k in ("id", "isrc", "durationInMillis", "albumName", "url")
            ]
        )
    write_table(output / "usages.csv", table)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--live", action="store_true")
    p.add_argument("--limit", type=int)
    p.add_argument("--source", type=Path, default=Path("reports/py03"))
    p.add_argument("--output", type=Path, default=Path("reports/py04"))
    args = p.parse_args()
    if args.source.resolve() == args.output.resolve():
        p.error("禁止覆盖来源报告")
    if args.limit is not None and args.limit <= 0:
        p.error("请求上限必须为正数")
    start = monotonic()
    uses = inputs(args.source)
    with closing(cache(Path(".cache/py04/cn.sqlite"))) as db:
        before = db.total_changes
        summary, rows, tracks = run(db, uses, args.live, args.limit)
        export(args.source, args.output, summary, rows, tracks)
        print(
            "新增请求记录",
            db.total_changes - before,
            "耗时",
            round(monotonic() - start, 3),
            summary["usages"],
            "录音",
            len(tracks),
            summary.get("stop", ""),
        )
    return int(bool(summary.get("stop") or summary["failures"]))


if __name__ == "__main__":
    raise SystemExit(main())
