"""Workspace-only replay of frozen evidence. Never import the old collector."""

import csv
import hashlib
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from typing import Any

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "reports/blind/2021-spring"
MANIFEST = {
    name: digest
    for digest, name in (
        line.split()
        for line in (HERE / "2021-spring.sha256")
        .read_text(encoding="utf-8")
        .splitlines()
    )
}
INPUTS = ("blind.json", "evidence.json", "songs.json", "holdout.csv", "validation.json")


def verify(directory: Path) -> None:
    for name, digest in MANIFEST.items():
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"首测摘要不符 {name}")


def overlap(note: str, aired: list[int]) -> list[int] | None:
    if not aired or not note:
        return None
    hits: set[int] = set()
    special = False
    for item in note.split("、"):
        if item == "特別編":
            special = True
            continue
        match = re.fullmatch(r"#?(\d+)(～(?:#?(\d+))?)?", item)
        if not match:
            return None
        start = int(match[1])
        end = (
            int(match[3])
            if match[3]
            else (max(start, max(aired)) if match[2] else start)
        )
        if end < start:
            return None
        hits.update(n for n in aired if start <= n <= end)
    return None if special and not hits else sorted(hits)


def analyze(files: dict[str, bytes]) -> dict[str, Any]:
    old = json.loads(files["blind.json"])
    d = json.loads(files["evidence.json"])
    songs = json.loads(files["songs.json"])["songs"]
    validation = json.loads(files["validation.json"])
    holdout = list(
        csv.DictReader(io.StringIO(files["holdout.csv"].decode("utf-8-sig")))
    )
    works, uses, exceptions, records = (
        d["works"],
        d["uses"],
        d["exceptions"],
        d["records"],
    )
    linked = [ref for use in uses for ref in use["refs"]]
    refs = [r["ref"] for r in records]
    if len(set(refs)) != len(refs) or Counter(refs) != Counter(
        linked + [r["ref"] for r in exceptions]
    ):
        raise ValueError("来源遗漏或重复")
    if Counter(
        (r["song"], r["wid"], r["role"], r["sequence"]) for r in uses
    ) != Counter(
        (s["number"], u["wid"], u["role"], u["sequence"])
        for s in songs
        for u in s["uses"]
    ):
        raise ValueError("歌曲用途关联不一致")
    counts = {
        "scope": len(works),
        "songs": len(songs),
        "final": len(uses),
        "single": sum(len(u["sites"]) == 1 for u in uses),
        "holdout": len(holdout),
        "matched": sum(int(r["首稿命中"]) for r in holdout),
        "artist": sum(int(r["含署名命中"]) for r in holdout),
    }
    if (
        any(old[k] != v for k, v in counts.items())
        or validation["raw"] != len(refs)
        or validation["linked"] != len(linked)
    ):
        raise ValueError("旧统计复算不一致")
    cases = []
    for row in uses + exceptions:
        reason = row.get("reason", row.get("ownership"))
        if reason not in ("连续半年番", "归入 2021-winter", "待核续播分集"):
            continue
        aired = works[row["wid"]]["aired"]
        notes = (
            row["episodes"] if "episodes" in row else [row["site"] + " " + row["note"]]
        )
        checks = [overlap(n.partition(" ")[2], aired) for n in notes]
        status = "待核"
        if checks and all(checks):
            status = "有交集"
        elif checks and all(c == [] for c in checks):
            status = "无交集"
        cases.append(
            dict(
                原判=reason,
                分集=status,
                作品=row["work"],
                用途=row["role"],
                曲名=row["title"],
                演唱=row["artist"],
                依据=notes,
                春季集号=aired,
                交集=checks,
                来源编号=row["refs"] if "refs" in row else [row["ref"]],
            )
        )
    return {
        "period": old["period"],
        "legacy": counts,
        "raw": len(refs),
        "linked": len(linked),
        "exceptions": dict(Counter(r["reason"] for r in exceptions)),
        "formats": dict(Counter(w["format"] for w in works.values())),
        "roles": dict(Counter(u["role"] for u in uses)),
        "without_uses": len(set(works) - {u["wid"] for u in uses}),
        "review": {
            reason: dict(Counter(c["分集"] for c in cases if c["原判"] == reason))
            for reason in sorted({r["原判"] for r in cases})
        },
        "limits": [
            "特别篇未核，交集只计算数字集号。连续半年番按用途计，例外按来源行计，不能相加。分集交集只供复核。",
            "旧检索编号未核录音。未验证制作归属、官方季度、剧场版、插曲、国区或完整召回。",
        ],
        "cases": cases,
    }


def replay(source: Path) -> dict[str, Any]:
    verify(source)
    with TemporaryDirectory() as folder:
        copy = Path(folder)
        for name in INPUTS:
            (copy / name).write_bytes((source / name).read_bytes())
        runs = []
        previous = None
        for _ in range(3):
            start = perf_counter()
            data = {name: (copy / name).read_bytes() for name in INPUTS}
            if any(
                hashlib.sha256(value).hexdigest() != MANIFEST[name]
                for name, value in data.items()
            ):
                raise ValueError("副本不一致")
            result = analyze(data)
            if previous is not None and result != previous:
                raise ValueError("重放结果不稳定")
            previous = result
            runs.append(
                {
                    "snapshot_hits": len(data),
                    "snapshot_reads": len(INPUTS),
                    "seconds": round(perf_counter() - start, 6),
                }
            )
    verify(source)
    return {
        "timing": "副本读取、摘要、解析与比对，不含复制。命中按本地文件计，未运行采集器。",
        "runs": runs,
        **result,
    }


def main() -> None:
    requests = []

    def guard(event: str, args: tuple[object, ...]) -> None:
        if event in {"socket.connect", "socket.sendto", "socket.getaddrinfo"}:
            requests.append(event)
            raise PermissionError("禁止联网")

    sys.addaudithook(guard)
    try:
        result = replay(SOURCE)
    except (OSError, ValueError, KeyError) as error:
        sys.stderr.write(
            json.dumps(
                {"failures": 1, "error": str(error), "network_attempts": len(requests)},
                ensure_ascii=False,
            )
            + "\n"
        )
        raise SystemExit(1) from error
    report = HERE.parent / "reports/py01.json"
    report.parent.mkdir(exist_ok=True)
    report.write_text(
        json.dumps(
            {"network_attempts": len(requests), "failures": 0, **result},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
