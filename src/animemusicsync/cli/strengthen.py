"""Replay frozen PY06 samples and separately audit all selected recordings offline."""

import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from animemusicsync.cli.evaluate import BASE, freeze
from animemusicsync.cli.quarter import write_table
from animemusicsync.matching.audit import ratio
from animemusicsync.matching.catalog import inputs, saved
from animemusicsync.matching.crosscheck import (
    Catalog,
    Credits,
    compilation_trials,
    term,
)
from animemusicsync.sources.freeze import digest
from animemusicsync.sources.season import Row, encode

OUT = BASE / "strength"


def snapshot() -> Catalog:
    for entry in (OUT / "baseline.sha256").read_text().splitlines():
        sha, path = entry.split("  ", 1)
        if digest(Path(path).read_bytes()) != sha:
            raise ValueError("冻结文件变化 " + path)
    local = Path(".cache/py06/catalog.json")
    if not local.exists():
        uri = Path(".cache/py04/cn.sqlite").resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as db:
            local.parent.mkdir(parents=True, exist_ok=True)
            freeze(local, saved(db))
    raw = local.read_bytes()
    freeze(OUT / "catalog_hash.json", dict(sha256=digest(raw)))
    return Catalog(json.loads(raw))


def by_line(tracks: list[Row]) -> dict[int, str]:
    out = {}
    seen = set()
    for t in tracks:
        code = t["song"]["isrc"]
        if code in seen or not t["lines"]:
            raise ValueError("重复录音或缺用途")
        seen.add(code)
        for line in t["lines"]:
            if line in out:
                raise ValueError("一条用途对应多个录音")
            out[line] = code
    return out


def trial_tracks(
    trials: list[Row], checks: dict[int, Row], tracks: list[Row]
) -> list[Row]:
    grouped: dict[str, Row] = {}
    old = by_line(tracks)
    for t in trials:
        code = t["song"]["isrc"]
        line = t["line"]
        if (
            line in old
            or code in old.values()
            or not checks[line]["usage"].get("method")
        ):
            continue
        track = grouped.setdefault(
            code, dict(song=t["song"], lines=[], support=t["support"])
        )
        if track["song"]["id"] != t["song"]["id"]:
            raise ValueError("同录音候选版本冲突")
        track["lines"].append(line)
    return list(grouped.values())


def audit_season(
    period: str, catalog: Catalog
) -> tuple[list[Row], list[Row], list[Row]]:
    root = BASE / period
    prior = json.loads((root / "repeat.json").read_bytes())
    folder = (
        Path("reports/py03")
        if period == "2021-spring"
        else root / "corrected"
        if (root / "corrected").exists()
        else root / "py03"
    )
    freeze(
        OUT / (period + "-sources.json"),
        {
            k: digest((folder / k).read_bytes())
            for k in ("review.json", "comparison.json", "summary.json")
        },
    )
    available = inputs(folder)
    data = json.loads((folder / "review.json").read_bytes())
    if data["period"] != period or prior["period"] != period:
        raise ValueError("季度不一致")
    credits = Credits(data, json.loads((folder / "comparison.json").read_bytes()))
    checks = {i + 1: credits.check(i, catalog) for i in range(len(available))}
    before = by_line(prior["tracks"])
    if any(i not in checks for i in before):
        raise ValueError("来源行缺失")
    links = []
    for r in prior["cases"]:
        match = [i + 1 for i, c in enumerate(credits.candidates) if credits.same(c, r)]
        links.append(match[0] if len(match) == 1 else 0)
    # Scope for new seasons remains the locked sample, including misses.
    scope = [u for u in available if period == "2021-spring" or u["line"] in links]
    trials = trial_tracks(compilation_trials(scope, catalog), checks, prior["tracks"])
    after = by_line(prior["tracks"] + trials)
    cases = []
    previous: dict[str, set[str]] = defaultdict(set)
    for r, line in zip(prior["cases"], links, strict=True):
        for code in r["selected"]:
            if code not in before.values():
                raise ValueError("样本与预选不一致")
            previous.setdefault(code, set())
            if r["expected"]:
                previous[code].add(r["expected"])
        expected = r["expected"]
        reason = r["reason"]
        basis = "原复测" if expected else ""
        proof = checks.get(line)
        meta = {}
        if not expected and proof:
            evidence = proof["usage"]
            meta = catalog.check(r, [term(r), term(credits.candidates[line - 1])])
            if not evidence["reason"] and meta["isrc"]:
                expected = meta["isrc"]
                reason = ""
                basis = evidence["method"] + " / " + meta["method"]
            else:
                reason = evidence["reason"] or meta["reason"]
        elif not expected and not proof:
            reason = "来源用途未唯一对应" if r["sources"] else "缺交叉用途证据"
            issues = {
                g["reason"]
                for g in data["issues"]
                for m in g["rows"]
                if m["wid"] in data["works"]
                and credits.same(dict(m, work=data["works"][m["wid"]]["name"]), r)
            }
            if len(issues) == 1:
                reason = "来源筛选 · " + next(iter(issues))
        original = set(r["selected"])
        if line in before:
            original.add(before[line])
        selected = original | ({after[line]} if line in after else set())
        cases.append(
            dict(
                period=period,
                rank=r["rank"],
                group=r["group"],
                work=r["work"],
                title=r["title"],
                role=r["role"],
                artist=r["artist"],
                line=line,
                baseline=r["expected"],
                expected=expected,
                reason=reason,
                basis=basis,
                metadata=meta,
                prior_evidence=r.get("evidence", {}),
                gate=available[line - 1]["blocked"]
                if line
                else "来源署名或作品未唯一对齐",
                original=sorted(original),
                selected=sorted(selected),
                sources=sorted(
                    set(r["sources"] + (proof["usage"]["urls"] if proof else []))
                ),
            )
        )
    recordings = []
    for t in prior["tracks"] + trials:
        song = t["song"]
        code = song["isrc"]
        verdict = set(previous.get(code, set()))
        prior_known = bool(verdict)
        evidence = [checks[i] for i in t["lines"]]
        for e in evidence:
            if e["expected"]:
                verdict.add(e["expected"])
        if len(verdict) > 1:
            status = "证据冲突"
        elif not verdict:
            status = "未决"
        elif code not in verdict:
            status = "录音不符"
        elif not prior_known and not any(
            song["id"] in e["recording"]["catalog_ids"]
            for e in evidence
            if e["expected"] == code
        ):
            status = "预选版本未核"
        else:
            status = "吻合"
        recordings.append(
            dict(
                period=period,
                code=code,
                song=song,
                lines=t["lines"],
                evidence=evidence,
                status=status,
                baseline=prior_known,
                trial=code not in before.values(),
                outside=code not in previous,
            )
        )
    return cases, recordings, trials


def distinct(known: list[Row]) -> list[Row]:
    unique: dict[tuple[str, str], Row] = {}
    for c in known:
        k = (c["period"], str(c["line"] or c["rank"]))
        previous = unique.setdefault(k, c)
        if any(
            previous[field] != c[field]
            for field in ("expected", "group", "original", "selected")
        ):
            raise ValueError("同一用途出现不同判定")
    return list(unique.values())


def summary(cases: list[Row], records: list[Row]) -> Row:
    recalls = {}
    for group in ("常规", "特殊", "插曲"):
        sample = [c for c in cases if c["group"] == group]
        known = [c for c in sample if c["expected"]]
        unique = distinct(known)
        recalls[group] = dict(
            unique_before=ratio(
                sum(c["expected"] in c["original"] for c in unique), len(unique)
            ),
            unique_after=ratio(
                sum(c["expected"] in c["selected"] for c in unique), len(unique)
            ),
            unique_recordings=len({(c["period"], c["expected"]) for c in unique}),
            unique_works=len({(c["period"], c["work"]) for c in unique}),
            sample=len(sample),
            unresolved=len(sample) - len(known),
            baseline=sum(bool(c["baseline"]) for c in sample),
            before=ratio(
                sum(c["expected"] in c["original"] for c in known), len(known)
            ),
            after=ratio(sum(c["expected"] in c["selected"] for c in known), len(known)),
        )
    old = [r for r in records if not r["trial"]]
    return dict(
        sample=len(cases),
        unresolved=sum(not c["expected"] for c in cases),
        recall=recalls,
        recordings=len(old),
        previous_known=sum(r["baseline"] for r in old),
        outside=sum(r["outside"] for r in old),
        newly_checked_outside=sum(r["outside"] and r["status"] == "吻合" for r in old),
        uncovered_sources=dict(
            Counter(
                e["reason"] for r in old if r["status"] == "未决" for e in r["evidence"]
            )
        ),
        original_status=dict(Counter(r["status"] for r in old)),
        trial_status=dict(Counter(r["status"] for r in records if r["trial"])),
        unknown=dict(Counter(c["reason"] for c in cases if not c["expected"])),
    )


def main() -> None:
    catalog = snapshot()
    cases: list[Row] = []
    records: list[Row] = []
    trials: list[Row] = []
    seasons = {}
    for batch in json.loads((BASE / "plan.json").read_bytes())["batches"]:
        for period in batch:
            c, r, t = audit_season(period, catalog)
            seasons[period] = summary(c, r)
            cases.extend(c)
            records.extend(r)
            trials.extend(dict(x, period=period) for x in t)
    totals = summary(cases, records)
    results = dict(
        totals,
        seasons=seasons,
        limits=[
            "分组 unique_before 与 unique_after 按同一季度同一用途行合并别名。无原始行号则按冻结抽样编号保留。未决数按原始抽样行计。",
            "六季冻结复测保持不变。预选按季度和 ISRC 逐个核查，召回保留原样本。别名对齐只纠正统计，不增加预选。",
            "吻合仅指公开用途和国区元数据交叉一致。资料可能同源，艺人编号与目录同属 Apple，未听音或核实全季真值。",
            "合辑补选为另存试验，计入试验后列，不回填原预览。试验与核查共用目录，结果不能当作独立盲测。",
        ],
    )
    for name, value in [
        ("summary", results),
        ("recordings", records),
        ("cases", cases),
        ("trials", trials),
    ]:
        (OUT / (name + ".json")).write_bytes(encode(value))
    write_table(
        OUT / "recordings.csv",
        [
            [
                "季度",
                "阶段",
                "用途行",
                "作品",
                "国区曲名",
                "国区演唱",
                "ISRC",
                "原状态",
                "核查",
                "依据或缺口",
                "国区链接",
            ]
        ]
        + [
            [
                r["period"],
                "补选试验" if r["trial"] else "冻结复测",
                ",".join(map(str, r["lines"])),
                r["evidence"][0]["work"],
                r["song"]["name"],
                r["song"]["artistName"],
                r["code"],
                "新增"
                if r["trial"]
                else "可判"
                if r["baseline"]
                else "未覆盖"
                if r["outside"]
                else "未决",
                r["status"],
                "原复测证据"
                if r["baseline"]
                else " / ".join(
                    e["reason"]
                    or e["usage"]["method"] + " · " + e["recording"]["method"]
                    for e in r["evidence"]
                ),
                r["song"]["url"],
            ]
            for r in records
        ],
    )
    write_table(
        OUT / "cases.csv",
        [
            [
                "季度",
                "作品",
                "用途",
                "分层",
                "曲名",
                "演唱",
                "用途行",
                "原对照",
                "补强对照",
                "原预选命中",
                "含试验命中",
                "依据或缺口",
                "来源",
            ]
        ]
        + [
            [
                c["period"],
                c["work"],
                c["role"],
                c["group"],
                c["title"],
                c["artist"],
                str(c["line"] or ""),
                c["baseline"],
                c["expected"],
                *[
                    ("是" if c["expected"] in c[k] else "否")
                    if c["expected"]
                    else "未决"
                    for k in ("original", "selected")
                ],
                c["reason"] or c["basis"],
                " ".join(c["sources"]),
            ]
            for c in cases
        ],
    )
    print(totals)


if __name__ == "__main__":
    main()
