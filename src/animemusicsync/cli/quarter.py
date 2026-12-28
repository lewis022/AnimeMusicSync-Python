"""Quarterly read-only research. No login or Apple Music calls."""

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

from animemusicsync.sources.compare import compare, holdout, metrics
from animemusicsync.sources.draft import additional_roles, make_draft
from animemusicsync.sources.freeze import digest, freeze, read_frozen
from animemusicsync.sources.season import Cache, Row, acquire, encode, norm


def write_table(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(
            [
                [
                    "'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s
                    for s in row
                ]
                for row in rows
            ]
        )


def report(draft: Row, current: Row, rows: list[Row], out: Path) -> Row:
    before = compare(draft, rows)
    after = compare(current, rows)
    summary: Row = {
        "period": draft["period"],
        "draft_sha256": digest(encode(draft)),
        "coverage": "partial",
    }
    for label, data, checks in [("draft", draft, before), ("review", current, after)]:
        candidates = data["candidates"]
        covered = {r["wid"] for r in candidates}
        summary[label] = dict(
            works=len(data["works"]),
            with_credits=len(covered),
            usages=len(candidates),
            provisional_queries=len(
                {(norm(r["title"]), norm(r["artist"])) for r in candidates}
            ),
            roles=dict(Counter(r["role"] for r in candidates)),
            basis=dict(Counter(r["basis"] for r in candidates)),
            exceptions=dict(Counter(r["reason"] for r in data["issues"])),
            overall=metrics(checks),
            oped=metrics([r for r in checks if r["role"] in ("OP", "ED")]),
            per_source={
                s: metrics([r for r in checks if r["source"] == s])
                for s in ("ranking", "anishima")
            },
        )

    def identity(r: Row) -> tuple[str, ...]:
        return tuple(r[k] for k in ("source", "work", "title", "role"))

    notes = {identity(r): r["reason"] for r in current.get("audit_notes", [])}
    flags: dict[int, list[str]] = {}
    audit = []
    for i, (a, b) in enumerate(zip(before, after, strict=True)):
        other = [
            j
            for j, c in enumerate(current["candidates"])
            if norm(c["title"]) == norm(b["title"]) and j not in b["usage"]
        ]
        reason = (
            "署名一致"
            if b["signed"]
            else "署名待核"
            if b["usage"]
            else "同曲名，核对作品或用途"
            if other
            else "未命中，核对分集、范围或缺项"
        )
        if not b["signed"]:
            reason = notes.get(identity(b), reason)
            for j in b["usage"] + other:
                flags.setdefault(j, []).append(str(i + 1))
        audit.append(
            dict(
                source_row=i + 1,
                input=rows[i],
                draft_indices=a["usage"],
                draft_signed=a["signed"],
                review_indices=b["usage"],
                review_signed=b["signed"],
                other_title_indices=other,
                reason=reason,
            )
        )
    table = [
        [
            "用途编号",
            "作品",
            "类型",
            "用途",
            "曲名",
            "演唱",
            "当季集号",
            "归季依据",
            "来源数",
            "对照行待核",
            "来源",
        ]
    ]
    for j, r in enumerate(current["candidates"]):
        sources = sorted({s["url"] for s in r["rows"]})
        table.append(
            [
                str(j + 1),
                r["work"],
                current["works"][r["wid"]]["format"],
                r["role"],
                r["title"],
                r["artist"],
                "、".join(map(str, r["episodes"])),
                r["basis"],
                str(len(sources)),
                ",".join(flags.get(j, [])),
                " ".join(sources),
            ]
        )
    write_table(out / "usages.csv", table)
    write_table(
        out / "issues.csv",
        [["原因", "作品", "用途", "曲名", "署名", "原分集", "来源", "原编号"]]
        + [
            [
                g["reason"],
                current["works"].get(r["wid"], {}).get("name", r.get("work", "")),
                r["role"],
                r["title"],
                r["artist"],
                r["note"],
                r["url"],
                r["ref"],
            ]
            for g in current["issues"]
            for r in g["rows"]
        ],
    )
    table = [
        [
            "对照行",
            "来源",
            "作品",
            "用途",
            "曲名",
            "演唱",
            "首稿用途命中",
            "首稿含署名",
            "复核用途命中",
            "复核含署名",
            "处理",
            "证据",
        ]
    ]
    for record in audit:
        item = record["input"]
        table.append(
            [
                str(record["source_row"]),
                item["source"],
                item["work"],
                item["role"],
                item["title"],
                item["artist"],
                *[
                    str(int(bool(record[k])))
                    for k in (
                        "draft_indices",
                        "draft_signed",
                        "review_indices",
                        "review_signed",
                    )
                ],
                record["reason"],
                item["url"],
            ]
        )
    write_table(out / "comparison.csv", table)
    covered = {r["wid"] for r in current["candidates"]}
    write_table(
        out / "uncovered.csv",
        [["未提取用途的作品", "类型", "来源", "日历"]]
        + [
            [w["name"], w["format"], w.get("url", ""), w.get("calendar", "")]
            for k, w in current["works"].items()
            if k not in covered
        ],
    )
    summary["flagged_usages"] = len(flags)
    summary["single_source_usages"] = sum(
        len({x["url"] for x in r["rows"]}) == 1 for r in current["candidates"]
    )
    summary["holdout_sha256"] = digest(encode(rows))
    summary["draft_single_source"] = {}
    for count in ("single", "multiple"):
        selected = {
            j
            for j, c in enumerate(draft["candidates"])
            if (len({r["url"] for r in c["rows"]}) == 1) == (count == "single")
        }
        summary["draft_single_source"][count] = dict(
            total=len(selected),
            usage_confirmed=len(
                selected.intersection(i for r in before for i in r["usage"])
            ),
            artist_confirmed=len(
                selected.intersection(i for r in before for i in r["signed"])
            ),
        )
    summary["limits"] = [
        "候选用途仅供只读核查，录音、国区可用性未核。对照分母含季外、器乐和重复来源行。",
        "待核行不得直接用于写入。补证含人工查阅的公开文字，非新季度盲测。",
    ]
    for file, obj in (
        ("review.json", current),
        ("comparison.json", audit),
        ("summary.json", summary),
    ):
        (out / file).write_bytes(encode(obj))
    return summary


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("period")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    if not re.fullmatch(r"[0-9]{4}-(winter|spring|summer|fall)", args.period):
        p.error("季度格式示例 2021-spring")
    out = args.output or (
        Path("reports/py03")
        if args.period == "2021-spring"
        else Path("reports/py03") / args.period
    )
    cache = Cache(Path(".cache/py03/raw"), args.offline)
    result = generate(args.period, cache, out, Path("tests/fixtures"))
    print(result["review"], "缓存读取", cache.hits, "请求", cache.requests)


def generate(period: str, cache: Cache, out: Path, fixtures: Path | None = None) -> Row:
    if not re.fullmatch(r"[0-9]{4}-(winter|spring|summer|fall)", period):
        raise ValueError("季度格式不正确")
    rules_path = (fixtures or out) / (period + ".json")
    rules: Row = dict(
        period=period,
        aliases={},
        supplement=[],
        exclude_media={},
        exclude_calendar={},
        parts={},
        extra_dates={},
        origins={},
        movie_dates={},
    )
    if fixtures and rules_path.exists():
        rules = json.loads(rules_path.read_bytes())
    if rules["period"] != period:
        raise ValueError("补证与季度不符")
    freeze(cache, rules, out)
    draft = read_frozen(out)
    checks = holdout(out, cache)
    review_path = rules_path.with_name(period + "-review.json")
    extra: Row = (
        json.loads(review_path.read_bytes())
        if fixtures and review_path.exists()
        else dict(aliases={}, supplement=[], extra_dates={})
    )
    rules["origins"].update(extra.get("origins", {}))
    rules["aliases"].update(extra["aliases"])
    rules["supplement"].extend(extra["supplement"])
    rules["web_episodes"] = extra["extra_dates"]
    data = acquire(cache, period)
    if digest(encode(data)) != draft["inputs"]["data"]:
        raise ValueError("首稿后来源发生变化")
    current = make_draft(data, rules)
    additional_roles(data, current)
    current["audit_notes"] = extra.get("audit_notes", [])
    return report(draft, current, checks, out)


if __name__ == "__main__":
    main()
