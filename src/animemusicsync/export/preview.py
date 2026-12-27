"""Build one ordered view for the desktop and the workbook."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from animemusicsync.policy import SongUse
from animemusicsync.sources.freeze import digest
from animemusicsync.sources.season import Row, encode

Table = list[list[str]]
LABELS = ("OP", "ED", "特殊 ED", "插曲", "其他")


@dataclass(frozen=True)
class Recording:
    id: str
    name: str
    artist: str
    album: str
    isrc: str
    duration: int


@dataclass
class Preview:
    period: str
    tables: dict[str, Table]
    counts: dict[str, int]
    recordings: tuple[Recording, ...] = ()

    def diagnostics(self) -> bytes:
        return encode(
            {
                "stage": "PY05",
                "region": "cn",
                "period": self.period,
                "counts": self.counts,
            }
        )


def date_label(work: Row) -> str:
    start = work.get("start") or {}
    parts = []
    for k, width in [("year", 4), ("month", 2), ("day", 2)]:
        if not start.get(k):
            break
        parts.append(str(int(start[k])).zfill(width))
    return "-".join(parts) or "未知"


def role(c: Row) -> SongUse:
    if c["role"] == "ED":
        notes = [r.get("note", "") for r in c["rows"]]
        if any(re.search(r"特殊ED|特別ED|スペシャルED", n, re.I) for n in notes) or (
            len(c["episodes"]) == 1
            and any(
                re.fullmatch(r"[#＃]" + str(c["episodes"][0]), n.strip()) for n in notes
            )
        ):
            return SongUse.SPECIAL_ENDING
        return SongUse.ENDING
    return {"OP": SongUse.OPENING, "IN": SongUse.INSERT}.get(c["role"], SongUse.OTHER)


def public_link(s: str) -> str:
    if not s or len(s) > 2000 or any(ch.isspace() for ch in s):
        return ""
    u = urlsplit(s)
    if (
        u.scheme != "https"
        or not re.fullmatch("[a-zA-Z0-9.-]+", u.netloc)
        or u.fragment
    ):
        return ""
    if u.query and not (
        (u.hostname == "music.apple.com" and re.fullmatch("i=[0-9]+", u.query))
        or (
            u.hostname == "www.youtube.com"
            and re.fullmatch("v=[a-zA-Z0-9_-]+", u.query)
        )
    ):
        return ""
    return s


def load_preview(root: Path) -> Preview:
    source = root / "py03"
    catalog = root / "py04"
    summary = json.loads((catalog / "summary.json").read_bytes())
    period = summary["period"]
    if (
        not re.fullmatch(r"\d{4}-(spring|winter|summer|fall)", period)
        or summary["region"] != "cn"
    ):
        raise ValueError("季度或地区错误")
    raw = (source / "review.json").read_bytes()
    if (
        digest(raw) != summary["sources"]["review.json"]
        or digest((source / "comparison.json").read_bytes())
        != summary["sources"]["comparison.json"]
    ):
        raise ValueError("来源与匹配报告不一致")
    data = json.loads(raw)
    works = data["works"]
    rows = json.loads((catalog / "usages.json").read_bytes())
    tracks = json.loads((catalog / "tracks.json").read_bytes())
    candidates = data["candidates"]
    if (
        data["period"] != period
        or len(rows) != len(candidates)
        or len(tracks) != summary["recordings"]
        or Counter(r["status"] for r in rows) != summary["usages"]
        or len({t["song"]["isrc"] for t in tracks}) != len(tracks)
    ):
        raise ValueError("摘要不一致")
    by_line = {i: t for t in tracks for i in t["lines"]}
    if len(by_line) != sum(len(t["lines"]) for t in tracks) or set(by_line) != {
        i for i, r in enumerate(rows, 1) if r["status"] == "预选"
    }:
        raise ValueError("录音归属错误")
    dates = {k: date_label(w) for k, w in works.items()}

    def order(k: str) -> tuple[str, str, str]:
        return dates[k].ljust(10, "9"), works[k]["name"], k

    def sequence(i: int) -> tuple[tuple[str, str, str], int, int, int]:
        c = candidates[i]
        return (
            order(c["wid"]),
            role(c).value,
            min(
                (int(m["seq"]) for m in c["rows"] if m.get("seq") is not None),
                default=i + 1,
            ),
            i,
        )

    songs = [
        [
            "首播",
            "动画",
            "用途",
            "曲名",
            "演唱",
            "集数",
            "状态",
            "版本",
            "专辑",
            "ISRC",
            "国区链接",
            "用途编号",
        ]
    ]
    anime = [["首播", "动画", "类型", "用途数", "预选用途", "作品来源", "日历"]]
    issues = [["环节", "动画", "用途", "曲名", "分类", "详情", "来源", "用途编号"]]
    links = [["动画", "曲名", "用途编号", "资料链接"]]
    counts = Counter(r["wid"] for r in rows)
    chosen = Counter(r["wid"] for r in rows if r["status"] == "预选")
    for k in sorted(works, key=order):
        w = works[k]
        anime.append(
            [
                dates[k],
                w["name"],
                w["format"],
                str(counts[k]),
                str(chosen[k]),
                public_link(w.get("url", "")),
                public_link(w.get("calendar", "")),
            ]
        )
        if not counts[k]:
            issues.append(
                [
                    "覆盖",
                    w["name"],
                    "",
                    "",
                    "未提取用途",
                    "仍待补证",
                    anime[-1][5] or anime[-1][6],
                    "",
                ]
            )
    ordered: dict[str, Recording] = {}
    for i in sorted(range(len(rows)), key=sequence):
        c, r = candidates[i], rows[i]
        if r["line"] != i + 1 or any(
            r[k] != c[k] for k in ("wid", "work", "title", "artist", "role", "episodes")
        ):
            raise ValueError("用途错位")
        song = r.get("song", {})
        if i + 1 in by_line:
            t = by_line[i + 1]
            if (
                r["blocked"]
                or song != t["song"]
                or t["version"] != r["version"]
                or not public_link(song["url"]).startswith(
                    "https://music.apple.com/cn/album/"
                )
            ):
                raise ValueError("预选录音异常")
            if (
                not re.fullmatch("[0-9]+", song["id"])
                or not song["url"].endswith("?i=" + song["id"])
                or not song.get("playable")
                or not song["isrc"]
                or not song["name"]
                or not song["artistName"]
                or not song["durationInMillis"]
            ):
                raise ValueError("预选曲目缺少录音信息")
            ordered[song["id"]] = Recording(
                song["id"],
                song["name"],
                song["artistName"],
                song["albumName"],
                song["isrc"],
                song["durationInMillis"],
            )
        elif song:
            raise ValueError("非预选行含录音")
        label = LABELS[role(c).value]
        line = str(i + 1)
        urls = list(dict.fromkeys(public_link(m["url"]) for m in c["rows"]))
        if r.get("credit_source"):
            urls.append(public_link(r["credit_source"]))
        songs.append(
            [
                dates[c["wid"]],
                c["work"],
                label,
                c["title"],
                r.get("catalog_artist", c["artist"]),
                "、".join(map(str, c["episodes"])),
                r["status"],
                {"FULL": "完整版", "TV_SIZE": "TV Size"}.get(r.get("version", ""), ""),
                song.get("albumName", ""),
                song.get("isrc", ""),
                song.get("url", ""),
                line,
            ]
        )
        if not song:
            issues.append(
                [
                    "国区匹配",
                    c["work"],
                    label,
                    c["title"],
                    r["status"],
                    r["reason"],
                    next(filter(bool, urls), ""),
                    line,
                ]
            )
        for url in filter(bool, urls):
            links.append([c["work"], c["title"], line, url])
    for g in data["issues"]:
        for m in g["rows"]:
            issues.append(
                [
                    "来源筛选",
                    works.get(m["wid"], {}).get("name", m.get("work", "")),
                    m["role"],
                    m["title"],
                    g["reason"],
                    m["note"],
                    public_link(m["url"]),
                    "",
                ]
            )
    metrics = {
        "动画": len(works),
        "已提取用途的动画": len(counts),
        "预选涉及动画": len(chosen),
        "用途": len(rows),
        "去重录音": len(tracks),
        "待补动画": len(works) - len(counts),
    }
    for status in ("预选", "未匹配", "存疑", "隔离", "未发行", "读取失败", "待检索"):
        metrics[status] = sum(r["status"] == status for r in rows)
    overview = [
        ["统计项", "结果"],
        ["季度", period],
        ["地区", "中国大陆 · 只读预览"],
    ] + [[k, str(v)] for k, v in metrics.items()]
    overview.extend(
        [
            ["歌曲表", "每行是一条用途，同一录音可出现多次。"],
            ["特殊 ED", "按来源明确标记或仅标注单集的 ED 归类。"],
            ["异常表", "来源筛选、覆盖和匹配分开列出，条数不可直接相加。"],
            ["范围", "仅限已有资料。未匹配不等于未发行，预选未验证播放或全季召回。"],
        ]
    )
    if len(ordered) != len(tracks):
        raise ValueError("预选目录编号重复")
    return Preview(
        period,
        {"概览": overview, "歌曲": songs, "动画": anime, "异常": issues, "链接": links},
        metrics,
        tuple(ordered.values()),
    )
