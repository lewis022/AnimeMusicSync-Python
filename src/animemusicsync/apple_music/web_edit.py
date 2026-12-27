"""Windows playlist editing through the visible Apple Music web player only."""

import re
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import urlsplit

from animemusicsync.export.preview import Recording

from .delivery import Target
from .existing import app_data, private_provider
from .session import Stop

ROWS = 'main .songs-list-row, main [data-testid="track-list-item"], main [role="row"]:has([role="cell"])'
MENU = '[role="menuitem"]:visible, [role="menu"] button:visible'
REMOVE = re.compile(r"^(?:从播放列表移除|Remove from Playlist)$")
MORE = re.compile(r"^(?:更多|更多选项|More|More Options)$", re.I)
MISMATCH = "网页版歌单、曲序或操作未核实，请检查专用 Chrome 登录及同步状态。"


def address(target: Target) -> str:
    if not re.fullmatch(r"p\.[A-Za-z0-9_-]+", target.id):
        raise Stop("目标歌单无效")
    return "https://music.apple.com/cn/library/playlist/" + target.id


def check_page(
    page: Any, target: Target, tracks: tuple[Recording, ...], pos: int
) -> Any:
    url = urlsplit(page.url)
    if (
        url.scheme != "https"
        or url.netloc != "music.apple.com"
        or url.path.rstrip("/")
        not in ("/cn/library/playlist/" + target.id, "/library/playlist/" + target.id)
        or not 1 <= pos <= len(tracks)
    ):
        raise Stop(MISMATCH)
    heading = page.locator("main h1:visible")
    if heading.count() != 1 or heading.inner_text().strip() != target.name:
        raise Stop(MISMATCH)
    rows = page.locator(ROWS)
    # Reject partial rendering, alternate sorting and ambiguous versions.
    values = rows.evaluate_all("""rows => rows.map(row => [...row.querySelectorAll('*')]
        .filter(e => e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden')
        .map(e => e.innerText?.trim()).filter(Boolean))""")
    if len(values) != len(tracks):
        raise Stop(MISMATCH)
    for fields, t in zip(values, tracks, strict=True):
        if not all(x in fields for x in (t.name, t.artist, t.album)):
            raise Stop(MISMATCH)
    song = tracks[pos - 1]
    if (
        sum(
            all(x in fields for x in (song.name, song.artist, song.album))
            for fields in values
        )
        != 1
    ):
        raise Stop(MISMATCH)
    return rows.nth(pos - 1)


def prepare(
    page: Any, target: Target, tracks: tuple[Recording, ...], pos: int
) -> Callable[[], bool]:
    row = check_page(page, target, tracks, pos)
    if page.locator(MENU).count():
        raise Stop(MISMATCH)
    row.hover(timeout=3000)
    more = row.get_by_role("button", name=MORE)
    if more.count() != 1:
        raise Stop(MISMATCH)
    more.click(timeout=3000)
    items = page.locator(MENU).filter(has_text=REMOVE)
    items.first.wait_for(state="visible", timeout=3000)
    if items.count() != 1:
        raise Stop(MISMATCH)
    item = items.element_handle(timeout=1500)
    used = False

    def remove() -> bool:
        nonlocal used
        if used or len(tracks) < 2:
            raise Stop("禁止重复移除或清空歌单")
        used = True
        check_page(page, target, tracks, pos)
        if (
            items.count() != 1
            or not item.is_visible()
            or not REMOVE.fullmatch(item.inner_text().strip())
            or not item.evaluate(
                "(e, current) => e === current", items.element_handle(timeout=1000)
            )
        ):
            raise Stop(MISMATCH)
        item.click(timeout=4000)
        page.wait_for_function(
            "([sel,n]) => document.querySelectorAll(sel).length === n",
            arg=[ROWS, len(tracks) - 1],
            timeout=12000,
        )
        return True

    return remove


@contextmanager
def windows(
    target: Target, tracks: tuple[Recording, ...], pos: int
) -> Iterator[Callable[[], bool]]:
    if sys.platform != "win32":
        raise Stop("仅 Windows 使用专用 Chrome 编辑歌单")
    private_provider()
    from playwright.sync_api import Error, sync_playwright  # type: ignore[import-not-found]

    profile = app_data() / "PY02/.applemusic-mcp/chrome"
    if not profile.is_dir() or profile.resolve() != profile:
        raise Stop("未找到本应用专用 Chrome 登录，请先登录。")
    try:
        with sync_playwright() as driver:
            context = driver.chromium.launch_persistent_context(
                str(profile),
                channel="chrome",
                headless=False,
                chromium_sandbox=True,
                viewport={"width": 1440, "height": 900},
                accept_downloads=False,
            )
            try:
                page = context.new_page()
                page.set_default_timeout(10000)
                limited = []
                page.on(
                    "response",
                    lambda response: (
                        limited.append(True) if response.status == 429 else None
                    ),
                )
                page.goto(address(target), wait_until="domcontentloaded", timeout=25000)
                page.locator(ROWS).nth(len(tracks) - 1).wait_for(state="visible")
                remove = prepare(page, target, tracks, pos)
                if limited:
                    raise Stop("限流，已停止请求")
                yield remove
            finally:
                context.close()
    except Error:
        raise Stop(MISMATCH) from None
