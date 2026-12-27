"""Read an exact library playlist. Never follow remote pagination URLs."""

import json
import re
from collections.abc import Callable
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, build_opener

from .existing import cn_headers
from .session import NoRedirect, Stop


def _get(path: str, headers: dict[str, str]) -> dict[str, object]:
    req = Request("https://api.music.apple.com" + path, headers=headers)
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            data = json.load(response)
            if isinstance(data, dict):
                return data
    except HTTPError as error:
        error.close()
        if error.code == 429:
            raise Stop("限流，已停止请求") from None
        if error.code in (401, 403):
            raise Stop("权限原因未明，保留登录，不自动重试") from None
        raise Stop("读取失败，未重试") from None
    except (URLError, OSError, ValueError):
        raise Stop("网络或响应异常，保留登录") from None
    raise Stop("歌单响应异常")


def snapshot(
    playlist: str, fetch: Callable[[str], dict[str, object]]
) -> tuple[str, list[str], int]:
    if not re.fullmatch(r"p\.[A-Za-z0-9_-]+", playlist):
        raise Stop("目标歌单编号无效")
    base = "/v1/me/library/playlists/" + playlist
    rows = fetch(base)["data"]
    if (
        not isinstance(rows, list)
        or len(rows) != 1
        or rows[0]["type"] != "library-playlists"
        or rows[0]["id"] != playlist
    ):
        raise Stop("目标歌单不符")
    title = rows[0]["attributes"]["name"]
    if not isinstance(title, str) or not title:
        raise Stop("歌单名称无效")
    tracks = base + "/tracks"
    ids: list[str] = []
    pages = 0
    while True:
        query = "?limit=100" + (f"&offset={len(ids)}" if pages else "")
        page = fetch(tracks + query)
        pages += 1
        items = page["data"]
        if not isinstance(items, list) or len(items) > 100:
            raise Stop("分页响应异常")
        for row in items:
            if row["type"] != "library-songs":
                raise Stop("含非资料库歌曲")
            catalog = row["attributes"].get("playParams", {}).get("catalogId")
            if not isinstance(catalog, str) or not re.fullmatch("[0-9]+", catalog):
                raise Stop("缺少国区目录编号")
            ids.append(catalog)
        if "next" not in page:
            break
        link = page["next"]
        if not isinstance(link, str) or not items or pages >= 100:
            raise Stop("分页未完成")
        url = urlsplit(link)
        if (
            url.scheme
            or url.netloc
            or url.path != tracks
            or parse_qs(url.query).get("offset") != [str(len(ids))]
        ):
            raise Stop("分页目标或偏移异常")
    return title, ids, pages


def compare(
    playlist: str,
    name: str,
    expected: list[str],
    fetch: Callable[[str], dict[str, object]],
) -> dict[str, int | bool]:
    if not name or not expected or not all(re.fullmatch("[0-9]+", i) for i in expected):
        raise Stop("目标或曲目清单无效")
    title, ids, pages = snapshot(playlist, fetch)
    return dict(
        name_matches=title == name,
        pages=pages,
        count=len(ids),
        duplicates=len(ids) - len(set(ids)),
        ordered_ids_match=ids == expected,
    )


def verify(path: Path) -> int:
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(plan["ids"], list) or not isinstance(plan["name"], str):
            raise Stop("核对清单无效")
        headers = cn_headers()
        result = compare(
            plan["playlist"], plan["name"], plan["ids"], lambda url: _get(url, headers)
        )
        print_result = json.dumps(result, sort_keys=True)
        import sys

        sys.stdout.write(print_result + "\n")
        return 0 if result["name_matches"] and result["ordered_ids_match"] else 1
    except Stop:
        raise
    except Exception:
        raise Stop("核对清单或响应格式异常") from None
