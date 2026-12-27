"""Read-only desktop generation. Keep all user data outside the app bundle."""

import json
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from animemusicsync.apple_music.existing import cn_headers
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.catalog import export, run
from animemusicsync.cli.quarter import generate
from animemusicsync.export.preview import load_preview
from animemusicsync.matching.audit import alias_agreement
from animemusicsync.matching.catalog import cache, inputs
from animemusicsync.sources.season import SEASONS, Cache


def period_key(year: int, month: int) -> str:
    if year < 1900 or year > 9998 or month not in (1, 4, 7, 10):
        raise ValueError("请选择有效季度")
    return f"{year}-{SEASONS[(month - 1) // 3]}"


def prepare(
    home: Path,
    year: int,
    month: int,
    progress: Callable[[str], None],
    *,
    offline: bool = False,
) -> Path:
    period = period_key(year, month)
    root = home / period
    raw = home / "raw"
    if (raw / "STOP").exists() and not offline:
        raise Stop("来源已暂停，请稍后按使用说明手动恢复")
    progress("正在检查国区登录…")
    headers = {} if offline else cn_headers()
    progress("正在收集公开资料并核对当季用途，可能需要数分钟…")
    source = root / "py03"
    rules = (
        Path(__file__).resolve().parents[3] / "tests/fixtures"
        if not getattr(sys, "frozen", False)
        else Path(vars(sys)["_MEIPASS"]) / "rules"
    )
    generate(period, Cache(raw, offline), source, rules)
    progress("正在匹配国区录音，首次运行可能需要较长时间…")
    uses = inputs(source)
    comparison = json.loads((source / "comparison.json").read_bytes())
    evidence = rules / (period + "-catalog.json")
    proofs = json.loads(evidence.read_bytes()) if evidence.exists() else []
    for u in uses:
        if alias_agreement(u, comparison):
            u["blocked"] = ""
            u["term"] = u["term"].replace("...", "…")
        for proof in proofs:
            if all(proof[k] == u[k] for k in ("work", "role", "title", "artist")):
                u["album_evidence"] = [
                    dict(
                        id=proof["album_id"],
                        kind="compilation_evidence",
                        url=proof["release"],
                    )
                ]
    with closing(cache(home / "cn.sqlite")) as db:
        result, rows, tracks = run(db, uses, not offline, None, session_headers=headers)
    if result.get("stop"):
        raise Stop(result["stop"])
    if not offline and (result["pending"] or result["failures"]):
        raise Stop("目录匹配未完成，已保存进度。稍后可手动继续。")
    export(source, root / "py04", result, rows, tracks)
    load_preview(root)
    return root
