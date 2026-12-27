"""One selected playlist change. Replace in two independently verified steps."""

import sys
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

from . import native, web_edit
from .append import AppendPlan, _headers, _post, _verify
from .create import PLAYLISTS, record
from .delivery import fingerprint, pages
from .difference import Change, compare_recordings, inspect_playlist
from .readback import _get, snapshot
from .session import Stop


def action(change: Change) -> str:
    if change.before and change.label == "仅原单有" and change.after is None:
        return "移除"
    if change.before and change.after and change.label == "完整版候选":
        return "替换"
    return ""


def edit_once(root: Path, plan: AppendPlan, change: Change, *, confirmed: bool) -> str:
    diff, target = plan.diff, plan.target
    if (
        sys.platform not in ("darwin", "win32")
        or not confirmed
        or not action(change)
        or change.before is None
    ):
        raise Stop("仅限 Mac 或 Windows 上明确确认的一项移除或完整版替换")
    if compare_recordings(diff.old, diff.new) != diff or change not in diff.changes:
        raise Stop("差异已变化，停止操作")
    before = [t.id for t in diff.old]
    pos = change.before
    add = [diff.new[change.after - 1].id] if change.after else []
    expected = before + add if add else before[: pos - 1] + before[pos:]
    if not expected:
        raise Stop("禁止清空歌单")
    folder = root / fingerprint(target.id)
    pending = folder / "pending.json"
    op = fingerprint("edit:" + ",".join(before) + ">" + ",".join(expected))
    receipt = folder / op
    if pending.exists() or receipt.exists():
        raise Stop("已有更新记录，请只读对比，禁止重发")
    if inspect_playlist(plan.session, target, diff.new) != diff:
        raise Stop("歌单已变化，请重新对比")
    h = _headers(plan.session)
    if [
        r["id"] for r in pages(PLAYLISTS, h) if r["attributes"]["name"] == target.name
    ] != [target.id]:
        raise Stop("云端未找到唯一同名歌单，等待同步或核对目标")
    rows = _get(PLAYLISTS + "/" + target.id, h)["data"]
    if not isinstance(rows, list) or len(rows) != 1:
        raise Stop("歌单响应异常")
    row = rows[0]
    if row["id"] != target.id or row["attributes"].get("isPublic") is not False:
        raise Stop("仅支持已核实的私人歌单")
    local = native.match(target, diff.old) if sys.platform == "darwin" else None
    with (
        nullcontext(None) if local else web_edit.windows(target, diff.old, pos)
    ) as web_remove:
        h = _headers(plan.session)
        title, ids, n = snapshot(target.id, lambda p: _get(p, h))
        if title != target.name or ids != before:
            raise Stop("写前歌单已变化，请重新对比")
        try:
            receipt.mkdir(parents=True, mode=0o700)
            record(
                receipt / "operation.json",
                dict(
                    playlist=target.id,
                    name=title,
                    region="cn",
                    before=before,
                    pages=n,
                    add=add,
                    expected=expected,
                    selected=pos,
                    native_playlist=local.playlist if local else None,
                    native_track=local.ids[pos - 1] if local else None,
                    platform=sys.platform,
                    approved=datetime.now().astimezone().isoformat(),
                ),
            )
            record(pending, dict(operation=op))
        except FileExistsError:
            raise Stop("已有更新记录，禁止重发") from None
        if add:
            status = _post(target.id, add, h)
            record(receipt / "response.json", dict(status=status or "UNKNOWN"))
            if status == 429:
                raise Stop("限流，已停止请求，禁止重发")
        else:
            try:
                if web_remove is not None:
                    ok = web_remove()
                elif local:
                    ok = native.remove(target, local, pos)
                else:
                    raise Stop("未确认平台")
            except Exception:
                record(receipt / "response.json", dict(status="UNKNOWN"))
                raise Stop("移除结果未知，禁止重发，请只读对比") from None
            record(receipt / "response.json", dict(removed=ok))
        count = _verify(folder, target, h, op)
        if add:
            return "完整版已追加并回读。等待播放器同步后再只读对比，选中原 TV 版并确认移除以完成替换。"
        return f"已核实移除指定歌曲，剩余 {count} 首，其他曲序不变。"
