"""Read-only MusicKit session. Scope is local to one successful authorization."""

import json
import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from animemusicsync.policy import AuthEvent, clear_local_auth, storefront

ROOT = "/v1/me/library/playlist-folders?filter%5Bidentity%5D=playlistsroot"
FOLDERS = "/v1/me/library/playlist-folders?limit=100"
REGION = "/v1/me/storefront"


class Stop(Exception):
    """Only fixed messages may reach the UI."""


@dataclass(frozen=True)
class Session:
    scope: str
    token: str = field(repr=False)


class Vault(Protocol):
    def read(self) -> Session | None: ...
    def save(self, value: Session) -> None: ...
    def delete(self) -> None: ...


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


def get_id(path: str, developer: str, token: str) -> str:
    return read_id(
        path, {"Authorization": "Bearer " + developer, "Music-User-Token": token}
    )


def read_id(path: str, headers: dict[str, str]) -> str:
    children = re.fullmatch(
        r"/v1/me/library/playlist-folders/p\.[a-zA-Z0-9_-]+/children\?limit=1", path
    )
    if not children and path not in (REGION, ROOT, FOLDERS):
        raise Stop("不支持此请求")
    request = Request(
        "https://api.music.apple.com" + path,
        headers=headers,
    )
    try:
        with build_opener(NoRedirect()).open(request, timeout=12) as response:
            document = json.load(response)
            rows = document["data"]
            if children:
                if not isinstance(rows, list) or not all(
                    isinstance(row, dict)
                    and row.get("type")
                    in ("library-playlist-folders", "library-playlists")
                    and row.get("id")
                    for row in rows
                ):
                    raise Stop("子项响应异常")
                return "children" if rows else "no_children"
            if path == FOLDERS and isinstance(rows, list):
                if all(
                    isinstance(r, dict)
                    and r.get("type") == "library-playlist-folders"
                    and isinstance(r.get("id"), str)
                    and r["id"]
                    for r in rows
                ):
                    if not rows:
                        return "empty"
                    folder_id = str(rows[0]["id"])
                    if not re.fullmatch(r"p\.[a-zA-Z0-9_-]+", folder_id):
                        raise Stop("文件夹标识异常")
                    return read_id(
                        "/v1/me/library/playlist-folders/"
                        + folder_id
                        + "/children?limit=1",
                        headers,
                    )
                raise Stop("文件夹列表响应异常")
            if path == ROOT and rows == []:
                rows = document["meta"]["filters"]["identity"]["playlistsroot"]
            expected = "storefronts" if path == REGION else "library-playlist-folders"
            if len(rows) == 1 and rows[0]["type"] == expected:
                value = rows[0]["id"]
                if (
                    isinstance(value, str)
                    and value
                    and (path != ROOT or value == "p.playlistsroot")
                ):
                    return value
    except HTTPError as exc:
        exc.close()
        if exc.code == 429:
            raise Stop("限流，已停止请求，稍后手动重试") from None
        if exc.code in (401, 403):
            raise Stop("授权原因未确定，已保留登录。请检查项目配置或重新登录") from None
        raise Stop("Apple Music 读取失败") from None
    except (URLError, OSError, ValueError, KeyError, TypeError, IndexError):
        raise Stop("网络或响应异常，未清除登录") from None
    raise Stop("未能确认地区或根目录")


@dataclass
class Accounts:
    vault: Vault
    authorize: Callable[[str], str]
    fetch: Callable[[str, str, str], str] = get_id

    def end(self, event: AuthEvent) -> None:
        if clear_local_auth(event):
            self.vault.delete()

    def check(
        self, developer: str, *, switch: bool = False, folders: bool = False
    ) -> str:
        if not developer:
            raise Stop("缺少本项目的 MusicKit 开发者配置，未发起登录")
        session = self.vault.read()
        fresh = switch or session is None
        if switch or session is None:
            token = self.authorize(developer)
            if not token or not token.isascii() or not token.isprintable():
                raise Stop("未完成授权")
            session = Session(secrets.token_hex(16), token)
        region = self.fetch(REGION, developer, session.token)
        try:
            storefront(region)
        except ValueError:
            raise Stop("当前账号不是国区，已停止，未替换本地授权") from None
        if fresh:
            self.vault.save(session)
        if folders:
            self.fetch(ROOT, developer, session.token)
            return "国区已确认，根目录可读，未创建文件夹"
        return "国区授权有效"
