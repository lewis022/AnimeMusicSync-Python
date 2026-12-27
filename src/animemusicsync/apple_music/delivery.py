"""User-confirmed creation. One durable operation per session and normalized name."""

import hashlib
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from time import time_ns
from urllib.parse import parse_qs, urlsplit

from animemusicsync.export.preview import Recording
from animemusicsync.sources.season import Row

from .create import PLAYLISTS, payload, post_playlist, record, send_once
from .existing import cn_headers
from .readback import _get, compare
from .session import Stop

FOLDERS = "/v1/me/library/playlist-folders"
ROOT_ID = "p.playlistsroot"


def norm(name: str) -> str:
    return unicodedata.normalize("NFKC", name).strip().casefold()


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def session_id(headers: dict[str, str]) -> str:
    token = headers.get("Music-User-Token")
    if not token:
        raise Stop("请先在账号管理中登录国区 Apple Music")
    return fingerprint("AnimeMusicSync/creation/v1/" + token)


@dataclass(frozen=True)
class Target:
    id: str
    name: str


@dataclass(frozen=True)
class Plan:
    period: str
    title: str
    folder: Target
    tracks: tuple[Recording, ...]
    session: str = field(repr=False)

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(t.id for t in self.tracks)

    @property
    def description(self) -> str:
        return f"AnimeMusicSync · {self.period} · 动画歌曲"

    def approval(self) -> Row:
        if (
            not self.title.strip()
            or len(self.title) > 100
            or not self.title.isprintable()
        ):
            raise Stop("歌单名称需为 1 至 100 个可显示字符")
        if len({t.isrc for t in self.tracks}) != len(self.tracks):
            raise Stop("录音重复，请重新生成预览")
        return dict(
            period=self.period,
            region="cn",
            folder=self.folder.name,
            request=payload(self.folder.id, self.title, self.description, self.ids),
        )


def pages(path: str, headers: dict[str, str]) -> list[Row]:
    rows: list[Row] = []
    seen = set()
    for _ in range(100):
        suffix = f"&offset={len(rows)}" if rows else ""
        data = _get(path + "?limit=100" + suffix, headers)
        items = data["data"]
        if not isinstance(items, list):
            raise Stop("列表不完整，已停止")
        for item in items:
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("id"), str)
                or item["id"] in seen
                or not isinstance(item["attributes"]["name"], str)
            ):
                raise Stop("列表内容异常，已停止")
            seen.add(item["id"])
            rows.append(item)
        if "next" not in data:
            return rows
        link = data["next"]
        if not isinstance(link, str) or not items:
            raise Stop("列表页异常，已停止")
        url = urlsplit(link)
        if (
            url.scheme
            or url.netloc
            or url.path != path
            or parse_qs(url.query).get("offset") != [str(len(rows))]
        ):
            raise Stop("列表分页异常，已停止")
    raise Stop("未能完整读取列表，已停止")


def folders(headers: dict[str, str]) -> tuple[Target, ...]:
    result = [Target(ROOT_ID, "资料库顶层")]
    all_rows = pages(FOLDERS, headers)
    counts = Counter(norm(r["attributes"]["name"]) for r in all_rows)
    for r in all_rows:
        name = r["attributes"]["name"]
        if (
            r["type"] == "library-playlist-folders"
            and re.fullmatch(r"p\.[A-Za-z0-9_-]+", r["id"])
            and r["id"] != ROOT_ID
            and name.strip()
            and name != "资料库顶层"
            and counts[norm(name)] == 1
        ):
            result.append(Target(r["id"], name))
    return tuple(result)


def destinations() -> tuple[str, tuple[Target, ...]]:
    h = cn_headers()
    return session_id(h), folders(h)


def check_catalog(plan: Plan, h: dict[str, str]) -> None:
    for i in range(0, len(plan.tracks), 25):
        group = plan.tracks[i : i + 25]
        page = _get("/v1/catalog/cn/songs?ids=" + ",".join(t.id for t in group), h)
        rows = page["data"]
        if not isinstance(rows, list):
            raise Stop("国区曲目查询异常")
        by_id = {r["id"]: r["attributes"] for r in rows if r["type"] == "songs"}
        for t in group:
            a = by_id.get(t.id, {})
            if (
                (a.get("playParams") or {}).get("id") != t.id
                or a.get("isrc") != t.isrc
                or a.get("name") != t.name
                or a.get("artistName") != t.artist
                or a.get("albumName") != t.album
                or a.get("durationInMillis") != t.duration
            ):
                raise Stop("国区曲目已变化或不可用，未创建。请更新预览。")


def current(plan: Plan) -> dict[str, str]:
    h = cn_headers()
    if session_id(h) != plan.session:
        raise Stop("登录已变化，请关闭确认窗口后重新核对账号")
    return h


def location(home: Path, plan: Plan) -> Path:
    return home / plan.session / fingerprint(norm(plan.title))


def read_result(plan: Plan, folder: Path, pid: str, h: dict[str, str]) -> str:
    if not re.fullmatch(r"p\.[A-Za-z0-9_-]+", pid):
        raise Stop("歌单编号异常，禁止重发")
    at = _get(PLAYLISTS + "/" + pid + "?include=parent", h)["data"]
    if not isinstance(at, list) or len(at) != 1 or at[0]["id"] != pid:
        raise Stop("等待云端同步，请稍后重新核对")
    item = at[0]
    parent = item.get("relationships", {}).get("parent", {}).get("data", [])
    result = compare(pid, plan.title, list(plan.ids), lambda path: _get(path, h))
    result["parent_matches"] = [r["id"] for r in parent] == [plan.folder.id]
    result["private"] = item["attributes"].get("isPublic") is False
    record(folder / f"read-{time_ns()}.json", dict(id=pid, result=result))
    if not all(
        result[k]
        for k in ("name_matches", "ordered_ids_match", "parent_matches", "private")
    ):
        raise Stop("歌单内容、位置或隐私状态未核对通过，请稍后重新核对。不会重发。")
    return f"已核对「{plan.title}」 · {plan.folder.name} · {len(plan.ids)} 首，曲序一致"


def recover(plan: Plan, folder: Path, h: dict[str, str]) -> str:
    operation = json.loads((folder / "operation.json").read_bytes())
    if operation["approval"] != plan.approval():
        raise Stop("本机已有同名任务，清单或位置不同，禁止覆盖")
    response = folder / "response.json"
    pid = json.loads(response.read_bytes())["playlist"] if response.exists() else ""
    if not pid:
        choices = [
            r for r in pages(PLAYLISTS, h) if r["attributes"]["name"] == plan.title
        ]
        if len(choices) != 1 or choices[0]["id"] in operation["before"]["ids"]:
            raise Stop("曾经提交，暂未找到唯一目标。请稍后只读核对，禁止重发。")
        pid = choices[0]["id"]
    return read_result(plan, folder, pid, h)


def deliver(home: Path, plan: Plan, *, confirmed: bool) -> str:
    approved = plan.approval()
    h = current(plan)
    folder = location(home, plan)
    if (folder / "operation.json").exists():
        return recover(plan, folder, h)
    if not confirmed:
        raise Stop("尚未确认，不会创建歌单")
    if plan.folder not in folders(h):
        raise Stop("目标文件夹已变化，未创建")
    check_catalog(plan, h)
    existing = pages(PLAYLISTS, h)
    contents = (
        pages(FOLDERS + "/" + plan.folder.id + "/children", h)
        if plan.folder.id != ROOT_ID
        else []
    )
    if any(
        norm(r["attributes"]["name"]) == norm(plan.title) for r in existing + contents
    ):
        raise Stop("已有同名歌单或文件夹，请核实后再选择名称。未修改任何内容。")
    before = dict(
        conflicts=0,
        ids=[r["id"] for r in existing],
        children=[r["id"] for r in contents],
        confirmed_at=datetime.now().astimezone().isoformat(),
    )
    h = current(plan)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    pid = send_once(
        folder,
        approved,
        plan.approval(),
        before,
        lambda: post_playlist(approved["request"], h),
    )
    return read_result(plan, folder, pid, h)
