"""Read-only validation. Run one pre-registered season at a time."""

import argparse
import json
from contextlib import closing
from pathlib import Path

from animemusicsync.cli.catalog import run
from animemusicsync.matching.audit import (
    alias_agreement,
    corroborate,
    frame,
    identity,
    score,
)
from animemusicsync.matching.catalog import cache, inputs, saved
from animemusicsync.sources.compare import work_heading
from animemusicsync.sources.freeze import digest, read_frozen
from animemusicsync.sources.season import Row, encode

BASE = Path("reports/py06")


def freeze(path: Path, data: object) -> None:
    raw = encode(data)
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("冻结结果已变化，请另存复测")
    else:
        with path.open("xb") as f:
            f.write(raw)


def evaluate(period: str, live: bool, retest: bool) -> Row:
    raw = (BASE / "plan.json").read_bytes()
    if digest(raw) != (BASE / "plan.sha256").read_text().split()[0]:
        raise ValueError("分批计划变化")
    plan = json.loads(raw)
    if not any(period in b for b in plan["batches"]):
        raise ValueError("不在预锁清单")
    out = BASE / period
    out.mkdir(exist_ok=True)
    known = period == plan["batches"][0][0]
    folder = (Path("reports") if known else out) / "py03"
    sample = frame(folder, plan, known)
    freeze(out / "sample.json", sample)
    proofs = None
    if retest:
        if not (out / "first.json").is_file():
            raise ValueError("缺少首测")
        proofs = json.loads((BASE / "evidence.json").read_bytes()).get(period, {})
        if (out / "corrected").is_dir():
            corrected = out / "corrected"
            if read_frozen(corrected) != read_frozen(folder):
                raise ValueError("复测不得替换冻结首稿")
            folder = corrected
            sample = [dict(r, work=work_heading(r["work"])) for r in sample]
    keys = {identity(x) for x in sample}
    draft = read_frozen(folder)
    if (
        not known
        and json.loads((folder / "review.json").read_bytes())["candidates"]
        != draft["candidates"]
    ):
        raise ValueError("盲测首稿与复核输入不同")
    available = inputs(folder)
    uses = [r for r in available if known or identity(r) in keys]
    corrections = []
    aliases = []
    if retest:
        comparison = json.loads((folder / "comparison.json").read_bytes())
        for u in uses:
            if alias_agreement(u, comparison):
                u["blocked"] = ""
                aliases.append(u["line"])
                for x in sample:
                    if identity(x) == identity(u):
                        u["term"] = f"{x['title']} {x['artist']}".strip()
                        break
    changes = []
    for r in sample:
        proof = (proofs or {}).get(r["rank"][:16], {})
        if proof.get("corrects"):
            targets = [
                u
                for u in available
                if identity(u)[:3] == identity(r)[:3]
                and u["artist"] == proof["corrects"]
                and u["blocked"] == "对照差异"
            ]
            if len(targets) != 1 or not proof["usage"].startswith("https://"):
                raise ValueError("署名更正缺唯一对应证据")
            corrected_use = dict(
                targets[0],
                artist=r["artist"],
                term=f"{r['title']} {r['artist']}".strip(),
                blocked="",
            )
            uses = [u for u in uses if u["line"] != corrected_use["line"]] + [
                corrected_use
            ]
            corrections.append(corrected_use["line"])
        if proof.get("album_id"):
            for use in uses:
                if identity(use) == identity(r):
                    use["album_evidence"] = [
                        dict(
                            id=proof["album_id"],
                            kind="compilation_evidence",
                            url=proof["release"],
                        )
                    ]
                    changes.append(use["line"])
    extra = (
        tuple(dict.fromkeys(f"{x['title']} {x['artist']}".strip() for x in sample))
        if not known
        else ()
    )
    if known and retest:
        extra = tuple(
            dict.fromkeys(
                f"{r['title']} {r['artist']}".strip()
                for r in sample
                if corroborate(r, draft, [], {})[1] == "国区无精确同署名证据"
            )
        )
    uses.sort(key=lambda u: u["line"])
    with closing(cache(Path(".cache/py04/cn.sqlite"))) as db:
        summary, rows, tracks = run(db, uses, live, None, extra_terms=extra)
        active = {u["term"] for u in uses if not u["blocked"]} | set(extra)
        results = {k: v for k, v in saved(db).items() if k in active}
        if summary.get("stop") or summary["pending"]:
            (out / "pending.json").write_bytes(encode(summary))
            raise SystemExit(summary.get("stop", "缺少国区缓存，未计分"))
        if (
            known
            and not retest
            and encode(tracks) != Path("reports/py04/tracks.json").read_bytes()
        ):
            raise ValueError("首季预选变化")
        result = score(sample, draft, rows, tracks, results, proofs)
        if retest:
            first = json.loads((out / "first.json").read_bytes())
            first_rows = []
            candidates = json.loads((folder / "review.json").read_bytes())["candidates"]
            for t in first["tracks"]:
                for line in t["lines"]:
                    first_rows.append(dict(candidates[line - 1], song=t["song"]))
            baseline = score(
                sample, draft, first_rows, first["tracks"], results, proofs
            )
            result["baseline_with_same_evidence"] = {
                k: baseline[k] for k in ("precision", "recall")
            }
            result["verified_album_lines"] = changes
            result["alias_lines"] = aliases
            result["corrected_artist_lines"] = corrections
            result["original_sample_hash"] = first["sample_hash"]
        result.update(
            period=period,
            scope="已有整季预选" if known else "预锁分层抽样",
            draft=digest(encode(draft)),
            sample_hash=digest(encode(sample)),
            catalog=summary,
            tracks=tracks,
            source_works=len(draft["works"]),
            source_uses=len(draft["candidates"]),
            sample_works=len({x["work"] for x in sample}),
            sample_matched=len(rows),
        )
        if retest:
            (out / "repeat.json").write_bytes(encode(result))
        else:
            freeze(out / "first.json", result)
        (out / "pending.json").unlink(missing_ok=True)
        print(
            period,
            "缓存新增记录",
            db.total_changes,
            result["precision"],
            result["recall"],
        )
        return result


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("period")
    p.add_argument("--live", action="store_true")
    p.add_argument("--repeat", action="store_true")
    args = p.parse_args()
    evaluate(args.period, args.live, args.repeat)


if __name__ == "__main__":
    main()
