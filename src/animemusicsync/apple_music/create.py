"""One approved create per operation. Authentication and approval belong to the caller."""

import json
import os
import re
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener

from .session import NoRedirect, Stop

PLAYLISTS = "/v1/me/library/playlists"


def payload(
    parent: str, name: str, description: str, ids: tuple[str, ...]
) -> dict[str, object]:
    if (
        not re.fullmatch(r"p\.[A-Za-z0-9_-]+", parent)
        or not name.strip()
        or not ids
        or len(ids) != len(set(ids))
        or not all(re.fullmatch("[0-9]+", i) for i in ids)
    ):
        raise Stop("目标或曲目清单异常")
    return {
        "attributes": {"name": name, "description": description, "isPublic": False},
        "relationships": {
            "parent": {"data": [{"type": "library-playlist-folders", "id": parent}]},
            "tracks": {"data": [{"type": "songs", "id": i} for i in ids]},
        },
    }


def record(path: Path, data: object) -> None:
    """Exclusive, durable local record. An interrupted write still blocks resends."""
    with path.open("x", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, sort_keys=True)
        handle.flush()
        os.fsync(handle.fileno())
    fd = os.open(path.parent, os.O_RDONLY) if os.name == "posix" else None
    if fd is not None:
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def send_once(
    folder: Path,
    approved: dict[str, object],
    current: dict[str, object],
    before: dict[str, object],
    submit: Callable[[], tuple[int, str]],
) -> str:
    if approved != current or not approved or before.get("conflicts") != 0:
        raise Stop("批准范围不符或目标冲突，停止创建")
    try:
        record(
            folder / "operation.json",
            {"approval": approved, "before": before, "state": "UNKNOWN"},
        )
    except FileExistsError:
        raise Stop("已有操作记录，只允许回读") from None
    status, pid = submit()
    record(folder / "response.json", {"status": status, "playlist": pid})
    if status != 201 or not re.fullmatch(r"p\.[A-Za-z0-9_-]+", pid):
        raise Stop("限流，停止请求" if status == 429 else "创建未确认，禁止重发")
    return pid


def post_playlist(body: dict[str, object], headers: dict[str, str]) -> tuple[int, str]:
    req = Request(
        "https://api.music.apple.com" + PLAYLISTS,
        data=json.dumps(body).encode(),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=25) as response:
            rows = json.load(response)["data"]
            if len(rows) == 1 and rows[0]["type"] == "library-playlists":
                pid = rows[0]["id"]
                if isinstance(pid, str) and re.fullmatch(r"p\.[A-Za-z0-9_-]+", pid):
                    return response.status, pid
            return response.status, ""
    except HTTPError as exc:
        exc.close()
        return exc.code, ""
    except Exception:
        raise Stop("创建结果未知，只允许回读") from None
