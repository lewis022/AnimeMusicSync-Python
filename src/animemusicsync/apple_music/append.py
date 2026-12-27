"""One confirmed catalog-only append. Keep an unresolved attempt locked until readback."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from time import time_ns
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from .create import PLAYLISTS, record
from .delivery import Target, fingerprint, session_id
from .difference import Difference, compare_recordings, inspect_playlist
from .existing import cn_headers
from .readback import _get, snapshot
from .session import NoRedirect, Stop


@dataclass(frozen=True)
class AppendPlan:
    session: str = field(repr=False)
    target: Target
    diff: Difference

    def validate(self, root: Path) -> None:
        if (
            not re.fullmatch(r"p\.[A-Za-z0-9_-]+", self.target.id)
            or not self.target.name.strip()
        ):
            raise Stop("目标歌单无效")
        if compare_recordings(
            self.diff.old, self.diff.new
        ) != self.diff or not can_append(root, self.target, self.diff):
            raise Stop("仅允许追加纯新增曲目")


def _batch(ids: list[str]) -> str:
    return fingerprint(",".join(sorted(ids)))


def can_append(root: Path, target: Target, diff: Difference) -> bool:
    if not diff.additions or any(c.label != "新增" for c in diff.changes):
        return False
    if diff.append_only:
        return True
    # A previous tail append may put catalog entries out of preview order.
    # Accept only the exact sequence verified on this device, never manual edits.
    ids = [t.id for t in diff.old]
    receipt = root / fingerprint(target.id) / _batch(ids)
    verified = receipt / "verified.json"
    if not verified.is_file():
        return False
    check = json.loads(verified.read_text(encoding="utf-8"))
    previous = json.loads((receipt / "operation.json").read_text(encoding="utf-8"))
    return bool(
        check["count"] == len(ids)
        and previous["playlist"] == target.id
        and previous["name"] == target.name
        and previous["before"] + previous["add"] == ids
    )


def _post(pid: str, ids: list[str], headers: dict[str, str]) -> int:
    req = Request(
        "https://api.music.apple.com" + PLAYLISTS + "/" + pid + "/tracks",
        data=json.dumps(
            {"data": [{"id": sid, "type": "songs"} for sid in ids]}
        ).encode(),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=25) as response:
            return int(response.status)
    except HTTPError as exc:
        exc.close()
        return exc.code
    except Exception:
        return 0


def _headers(session: str) -> dict[str, str]:
    h = cn_headers()
    if session_id(h) != session:
        raise Stop("登录已变化，请重新选择歌单")
    return h


def _verify(folder: Path, target: Target, h: dict[str, str], op: str) -> int:
    receipt = folder / op
    plan = json.loads((receipt / "operation.json").read_text(encoding="utf-8"))
    title, ids, pages = snapshot(target.id, lambda p: _get(p, h))
    ok = (
        target.id == plan["playlist"]
        and title == target.name == plan["name"]
        and ids == plan.get("expected", plan["before"] + plan["add"])
    )
    record(
        receipt / f"read-{time_ns()}.json",
        dict(pages=pages, ordered_ids=ids, verified=ok),
    )
    if not ok:
        raise Stop("更新结果尚未核实，等待同步后只读对比，禁止重发")
    # Concurrent readers may observe the same operation. Only one can release it.
    try:
        record(receipt / "verified.json", dict(count=len(ids), pages=pages))
    except FileExistsError:
        return len(ids)
    (folder / "pending.json").unlink()
    return len(ids)


def verify_pending(root: Path, session: str, target: Target) -> int | None:
    folder = root / fingerprint(target.id)
    pending = folder / "pending.json"
    if not pending.exists():
        return None
    op = json.loads(pending.read_text(encoding="utf-8"))["operation"]
    if not isinstance(op, str) or not re.fullmatch("[0-9a-f]{64}", op):
        raise Stop("追加记录异常，禁止重发")
    return _verify(folder, target, _headers(session), op)


def append_once(root: Path, plan: AppendPlan, *, confirmed: bool) -> int:
    if not confirmed:
        raise Stop("未确认追加")
    plan.validate(root)
    target, diff = plan.target, plan.diff
    folder = root / fingerprint(target.id)
    pending = folder / "pending.json"
    before = [t.id for t in diff.old]
    add = [t.id for t in diff.additions]
    op = _batch(before + add)
    receipt = folder / op
    if pending.exists() or receipt.exists():
        raise Stop("已有追加记录，请先只读对比，禁止重发")
    if inspect_playlist(plan.session, target, diff.new) != diff:
        raise Stop("歌单已变化，请重新对比")
    h = _headers(plan.session)
    title, ids, pages = snapshot(target.id, lambda p: _get(p, h))
    if title != target.name or ids != before:
        raise Stop("歌单已变化，请重新对比")
    try:
        receipt.mkdir(mode=0o700, parents=True)
        record(
            receipt / "operation.json",
            dict(
                playlist=target.id,
                name=title,
                region="cn",
                before=ids,
                pages=pages,
                add=add,
                approved=datetime.now().astimezone().isoformat(),
            ),
        )
        record(pending, dict(operation=op))
    except FileExistsError:
        raise Stop("已有追加记录，禁止重发") from None
    status = _post(target.id, add, h)
    record(receipt / "response.json", dict(status=status or "UNKNOWN"))
    if status == 429:
        raise Stop("限流，已停止请求，禁止重发")
    return _verify(folder, target, h, op)
