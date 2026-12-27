"""Freeze the inputs and draft before any comparison source can be loaded."""

import hashlib
import json
from pathlib import Path

from .draft import make_draft
from .season import Cache, Row, acquire, encode


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def freeze(cache: Cache, rules: Row, out: Path) -> Row:
    data = acquire(cache, rules["period"])
    # Preserve historical parser behavior only for pre-versioned snapshots.
    exists = (out / "draft.json").exists()
    if exists and (out / "draft.sha256").exists():
        previous = read_frozen(out)
    elif exists:
        raise ValueError("首稿缺少校验文件，禁止自动采信")
    else:
        previous = {"parser": 2}
    legacy = previous.get("parser", 1) == 1
    draft = make_draft(data, rules, legacy=legacy)
    if not legacy:
        draft["parser"] = 2
    draft["inputs"] = {
        "data": digest(encode(data)),
        "rules": digest(encode(rules)),
        "atlas": len(data["atlas"]),
        "media": len(data["media"]),
        "calendar": len(data["titles"]),
    }
    draft["comparison"] = {
        "sources": ["ranking", "anishima"],
        "criterion": "按每条对照行匹配作品、用途、完整曲名，另计署名；不等于全季召回",
    }
    raw = encode(draft)
    out.mkdir(parents=True, exist_ok=True)
    for name, value in (
        ("draft.json", raw),
        ("draft.sha256", (digest(raw) + "\n").encode()),
    ):
        path = out / name
        if path.exists():
            if path.read_bytes() != value:
                raise ValueError("冻结首稿有变化，另建实验目录")
        else:
            with path.open("xb") as f:
                f.write(value)
    return draft


def read_frozen(out: Path) -> Row:
    raw = (out / "draft.json").read_bytes()
    if digest(raw) != (out / "draft.sha256").read_text().strip():
        raise ValueError("首稿校验失败")
    obj: Row = json.loads(raw)
    return obj
