"""Pool counts within a batch; never average percentages or extrapolate."""

import json
from collections import Counter

from animemusicsync.cli.evaluate import BASE
from animemusicsync.cli.quarter import write_table
from animemusicsync.matching.audit import ratio
from animemusicsync.sources.freeze import digest
from animemusicsync.sources.season import Row, encode


def pool(items: list[Row]) -> Row:
    def add(entries: list[Row], key: str) -> Row:
        n = sum(r[key] for r in entries)
        hit = sum(r["hit"] for r in entries)
        total = sum(r["denominator"] for r in entries)
        if not 0 <= hit <= total <= n:
            raise ValueError("无效分母")
        return dict(ratio(hit, total), **{key: n}, unresolved=n - total)

    return dict(
        precision=add([x["precision"] for x in items], "selected"),
        recall={
            g: add([x["recall"][g] for x in items], "sample")
            for g in ("常规", "特殊", "插曲")
        },
    )


def main() -> None:
    plan = json.loads((BASE / "plan.json").read_bytes())
    first: list[Row] = []
    repeats: list[Row] = []
    batches = []
    table = [
        [
            "季度",
            "作品",
            "用途",
            "分层",
            "曲名",
            "演唱",
            "首测预选 ISRC",
            "复测预选 ISRC",
            "对照 ISRC",
            "复测判定",
            "未决原因",
            "依据",
        ]
    ]
    for batch in plan["batches"]:
        for period in batch:
            folder = BASE / period
            if (folder / "pending.json").exists():
                raise ValueError("仍有未完成批次")
            before, after = [
                json.loads((folder / name).read_bytes())
                for name in ("first.json", "repeat.json")
            ]
            if (
                digest((folder / "sample.json").read_bytes()) != before["sample_hash"]
                or after["original_sample_hash"] != before["sample_hash"]
                or before["draft"] != after["draft"]
            ):
                raise ValueError("样本或首稿漂移")
            for a, b in zip(before["cases"], after["cases"], strict=True):
                if a["rank"] != b["rank"] or a["group"] != b["group"]:
                    raise ValueError("替换样本")
                refs = b.get("evidence", {})
                links = list(
                    dict.fromkeys(
                        b["sources"]
                        + [refs.get(k, "") for k in ("usage", "release") if refs.get(k)]
                    )
                )
                table.append(
                    [
                        period,
                        b["work"],
                        b["role"],
                        b["group"],
                        b["title"],
                        b["artist"],
                        " / ".join(a["selected"]),
                        " / ".join(b["selected"]),
                        b["expected"],
                        {None: "未决", True: "命中", False: "漏收或错版"}[b["hit"]],
                        b["reason"],
                        " ".join(links),
                    ]
                )
            first.append(before)
            repeats.append(after)
        batches.append(
            dict(
                periods=[r["period"] for r in repeats],
                first=pool(first),
                baseline_same_evidence=pool(
                    [r["baseline_with_same_evidence"] for r in repeats]
                ),
                repeat=pool(repeats),
            )
        )
    causes = Counter(c["reason"] for d in repeats for c in d["cases"] if c["reason"])
    result = dict(
        batches=batches,
        new_seasons=pool(repeats[1:]),
        unknown=dict(causes),
        confirmed_unavailable=sum(x["unavailable_confirmed"] for x in repeats),
        seasons=[
            {
                k: r[k]
                for k in (
                    "period",
                    "scope",
                    "source_works",
                    "source_uses",
                    "sample_works",
                    "precision",
                    "recall",
                    "verified_album_lines",
                    "alias_lines",
                    "corrected_artist_lines",
                )
            }
            for r in repeats
        ],
        limits=[
            "首季沿用已有预选，其余五季各抽查 24 条。汇总按季累计，不能外推全季。",
            "判定基于用途交叉资料和同一国区目录元数据，缺独立录音真值与播放验证。分母是可判样本，未决不视为错误或未上架。",
            "部分特殊用途及插曲由首稿补入抽样框，无法代表未采集的作品。复测包含公开资料人工补证，不作新盲测。",
            "2020 冬排名来源返回 404，仅用另一榜单。复测保持原抽样，去除旧版网页标题后缀。",
        ],
    )
    (BASE / "summary.json").write_bytes(encode(result))
    write_table(BASE / "cases.csv", table)
    print(batches[-1], result["new_seasons"], causes)


if __name__ == "__main__":
    main()
