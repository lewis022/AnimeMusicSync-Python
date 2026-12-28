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
from animemusicsync.matching.audit import (
    alias_agreement,
    aligned_sources,
    corroborated_variant,
    text,
)
from animemusicsync.matching.catalog import cache, inputs
from animemusicsync.matching.crosscheck import Credits
from animemusicsync.sources.season import SEASONS, Cache, Row


def period_key(year: int, month: int) -> str:
    if year < 1900 or year > 9998 or month not in (1, 4, 7, 10):
        raise ValueError("请选择有效季度")
    return f"{year}-{SEASONS[(month - 1) // 3]}"


def rules_directory() -> Path:
    if getattr(sys, "frozen", False):
        return Path(vars(sys)["_MEIPASS"]) / "rules"
    return Path(__file__).resolve().parents[3] / "tests/fixtures"


def verified_credits(rules: Path) -> list[Row]:
    proofs: list[Row] = json.loads((rules / "verified-credits.json").read_bytes())
    seen: set[tuple[str, ...]] = set()
    for p in proofs:
        key = tuple(p[k] for k in ("period", "work", "role", "title", "artist"))
        if (
            not all(key)
            or key in seen
            or not p["release"].startswith("https://")
            or (
                "localized" in p
                and (
                    set(p["localized"]) != {"title", "artist"}
                    or not all(
                        isinstance(x, str) and x.strip()
                        for x in p["localized"].values()
                    )
                )
            )
            or "isrc" in p
            or "song_id" in p
        ):
            raise ValueError("署名补证无效或重复")
        seen.add(key)
    return proofs


def apply_credit(use: Row, comparison: list[Row], proof: Row) -> None:
    """Admit only documented variants of one exact work, title, role and credit."""
    if not all(
        use[k] == proof[k] for k in ("work", "title", "role", "artist")
    ) or not proof["release"].startswith("https://"):
        return
    if "episodes" in proof and use["episodes"] != proof["episodes"]:
        return
    if use["blocked"]:
        i = use["line"] - 1
        conflicts = [
            x
            for x in comparison
            if not x["review_signed"]
            and i in x["review_indices"] + x["other_title_indices"]
        ]
        if (
            use["blocked"] != "对照差异"
            or not conflicts
            or not proof.get("alternate")
            or not all(
                x["review_indices"] == [i]
                and x["input"]["artist"] == proof["alternate"]
                and text(x["input"]["work"]) == text(use["work"])
                and text(x["input"]["title"]) == text(use["title"])
                and x["input"]["role"] == use["role"]
                for x in conflicts
            )
        ):
            return
        use["blocked"] = ""
    use["credit_source"] = proof["release"]
    if "localized" in proof:
        use["localized"] = proof["localized"]
    if "catalog_artist" in proof:
        use["catalog_artist"] = proof["catalog_artist"]
        use["term"] = f"{use['title']} {proof['catalog_artist']}"
    if "compilation" in proof:
        use["album_evidence"] = [
            dict(
                id=proof["compilation"],
                kind="compilation_evidence",
                url=proof["release"],
            )
        ]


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
    rules = rules_directory()
    generate(period, Cache(raw, offline), source, rules)
    progress("正在匹配国区录音，首次运行可能需要较长时间…")
    uses, corroborated = season_inputs(source, rules, period)
    with closing(cache(home / "cn.sqlite")) as db:
        result, rows, tracks = run(
            db,
            uses,
            not offline,
            None,
            session_headers=headers,
            corroborated=corroborated,
        )
    if result.get("stop"):
        raise Stop(result["stop"])
    if not offline and (result["pending"] or result["failures"]):
        raise Stop("目录匹配未完成，已保存进度。稍后可手动继续。")
    export(source, root / "py04", result, rows, tracks)
    load_preview(root)
    return root


def season_inputs(source: Path, rules: Path, period: str) -> tuple[list[Row], set[int]]:
    uses = inputs(source)
    comparison = json.loads((source / "comparison.json").read_bytes())
    credits = Credits(json.loads((source / "review.json").read_bytes()), comparison)
    if credits.data["period"] != period:
        raise ValueError("季度与署名证据不一致")
    corroborated = {
        u["line"]
        for u in uses
        if not u["blocked"] and credits.usage(u["line"] - 1).get("method")
    }
    evidence = rules / (period + "-catalog.json")
    proofs = json.loads(evidence.read_bytes()) if evidence.exists() else []
    credits_for_period = [p for p in verified_credits(rules) if p["period"] == period]
    for u in uses:
        for proof in credits_for_period:
            apply_credit(u, comparison, proof)
        if (
            alias_agreement(u, comparison)
            or corroborated_variant(u, comparison)
            or aligned_sources(u, comparison)
        ):
            u["blocked"] = ""
            u["term"] = u["term"].replace("...", "…")
        if u["line"] in corroborated and not u.get("localized"):
            u["language_period"] = period
        for proof in proofs:
            if all(proof[k] == u[k] for k in ("work", "role", "title", "artist")):
                u["album_evidence"] = [
                    dict(
                        id=proof["album_id"],
                        kind="compilation_evidence",
                        url=proof["release"],
                    )
                ]
    return uses, corroborated
