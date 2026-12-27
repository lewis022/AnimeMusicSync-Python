"""Export the frozen comparison and the separate offline trial as one local workbook."""

import json
from urllib.parse import urlsplit

from animemusicsync.cli.strengthen import OUT, snapshot
from animemusicsync.export.preview import Preview, Table
from animemusicsync.export.workbook import publish
from animemusicsync.matching.crosscheck import Catalog, term
from animemusicsync.matching.recordings import album_id
from animemusicsync.sources.season import Row, encode


def gaps(cases: list[Row], catalog: Catalog) -> list[Row]:
    albums = {
        a["id"]: a
        for k, v in catalog.cache.items()
        if k.startswith("albums:")
        for a in v
    }
    out = []
    for c in cases:
        if not c["expected"] or c["expected"] in c["selected"]:
            continue
        queries = set(c["metadata"].get("queries", [])) | {term(c)}
        songs = {
            s["id"]: s
            for q in sorted(queries)
            for s in catalog.cache.get(q, [])
            if s["isrc"] == c["expected"] and album_id(s)
        }
        for song in songs.values():
            aid = album_id(song)
            album = albums.get(aid)
            reason = (
                "待核合辑出处"
                if album and album["compilation"]
                else "待核版本"
                if album
                else "缺国区专辑回读"
            )
            out.append(
                dict(
                    period=c["period"],
                    work=c["work"],
                    title=c["title"],
                    artist=c["artist"],
                    isrc=c["expected"],
                    album_id=aid,
                    url=song["url"],
                    reason=" · ".join(filter(bool, [c["gate"], reason])),
                )
            )
    return out


def main() -> None:
    data = json.loads((OUT / "summary.json").read_bytes())
    cases = json.loads((OUT / "cases.json").read_bytes())
    tracks = json.loads((OUT / "recordings.json").read_bytes())
    missing = gaps(cases, snapshot())
    overview: Table = [
        ["PY06 · 六季补强", "统计口径与结果"],
        ["范围", "2021 春复用已有预选，其他五季各抽查 24 条。原预览和歌单均未改动。"],
        [
            "冻结预选",
            f"{data['recordings']} 个录音，原可判 {data['previous_known']} 个，补强后 {data['original_status']['吻合']} 个吻合，仍有 {data['original_status']['未决']} 个未决。",
        ],
        [
            "样本覆盖",
            f"此前有 {data['outside']} 个录音不在已关联的对照行中，现有 {data['newly_checked_outside']} 个得到补充印证。",
        ],
        [
            "用途",
            f"保留冻结的 {len(cases)} 条样本行，可判 {len(cases) - data['unresolved']} 条。下方按季度及用途行去重，试验前后采用同一分母。",
        ],
        [
            "合辑补选",
            f"另列 {sum(r['trial'] for r in tracks)} 个录音、{sum(len(r['lines']) for r in tracks if r['trial'])} 条用途。试验依赖现有目录证据，不代表独立盲测结果。",
        ],
    ]
    for group in ("常规", "特殊", "插曲"):
        v = data["recall"][group]
        a, b = v["unique_before"], v["unique_after"]
        overview.append(
            [
                group + (" OP/ED" if group != "插曲" else ""),
                f"原预选 {a['hit']}/{a['denominator']}    →    含试验 {b['hit']}/{b['denominator']}"
                + (
                    f"（{b['hit'] / b['denominator']:.1%}）"
                    if b["denominator"]
                    else "（不可判）"
                ),
            ]
        )
    overview.extend([["限制", s] for s in data["limits"]])
    overview.append(
        [
            "待补录音",
            "列出可判但未命中的目录候选。确认用途和专辑后仍须通过原有的版本检查。",
        ]
    )
    pending: Table = [
        ["季度", "作品", "曲名", "演唱", "ISRC", "专辑编号", "缺口", "国区链接"]
    ]
    for m in missing:
        pending.append(
            [
                m[k]
                for k in (
                    "period",
                    "work",
                    "title",
                    "artist",
                    "isrc",
                    "album_id",
                    "reason",
                    "url",
                )
            ]
        )
    recordings: Table = [
        [
            "季度",
            "阶段",
            "作品",
            "国区曲名",
            "国区演唱",
            "原状态",
            "核查结果",
            "ISRC",
            "用途证据或缺口",
            "国区链接",
        ]
    ]
    uses: Table = [
        [
            "季度",
            "作品",
            "用途",
            "分层",
            "曲名",
            "演唱",
            "原用途行",
            "对照 ISRC",
            "原预选",
            "含试验",
            "依据或缺口",
        ]
    ]
    links: Table = [["季度", "作品", "曲名", "用途", "来源网站", "资料链接"]]
    for r in tracks:
        e = r["evidence"][0]
        s = r["song"]
        recordings.append(
            [
                r["period"],
                "补选试验" if r["trial"] else "原预选",
                e["work"],
                s["name"],
                s["artistName"],
                "新增"
                if r["trial"]
                else "原可判"
                if r["baseline"]
                else "未覆盖"
                if r["outside"]
                else "未决",
                r["status"],
                r["code"],
                "原复测证据"
                if r["baseline"]
                else "、".join(
                    x["reason"] or x["usage"]["method"] for x in r["evidence"]
                ),
                s["url"],
            ]
        )
        for proof in r["evidence"]:
            for u in proof["usage"]["urls"]:
                links.append(
                    [
                        r["period"],
                        proof["work"],
                        proof["title"],
                        proof["role"],
                        urlsplit(u).netloc,
                        u,
                    ]
                )
    for c in cases:
        uses.append(
            [
                c["period"],
                c["work"],
                c["role"],
                c["group"],
                c["title"],
                c["artist"],
                str(c["line"] or ""),
                c["expected"],
                *[
                    ("命中" if c["expected"] in c[k] else "未命中")
                    if c["expected"]
                    else "未决"
                    for k in ("original", "selected")
                ],
                c["reason"] or c["basis"],
            ]
        )
    p = Preview(
        "PY06 · 六季复核",
        {
            "概览": overview,
            "待补录音": pending,
            "录音核查": recordings,
            "用途对照": uses,
            "核查来源": links,
        },
        {},
    )
    (OUT / "missing.json").write_bytes(encode(missing))
    publish(OUT / "PY06.xlsx", p)


if __name__ == "__main__":
    main()
