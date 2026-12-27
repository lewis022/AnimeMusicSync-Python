"""Only run on an offline temporary browser context. No Apple login or real data."""

from typing import Any

from animemusicsync.export.preview import Recording

from .delivery import Target
from .session import Stop
from .web_edit import address, check_page, prepare


def smoke(page: Any) -> None:
    if page.url != "about:blank" or page.evaluate("navigator.onLine"):
        raise Stop("须在空白离线浏览器中测试")
    target = Target("p.offline", "演示歌单")
    a, b, c = (
        Recording(str(i), name, "Band", "Record", f"JPAAA210000{i}", 180000)
        for i, name in enumerate(["Blue", "Gold", "Red"], 1)
    )
    tv = Recording("4", "Red TVsize", "Band", "EP", "JPAAA2100004", 90000)
    tracks = (a, tv, b, c)
    rows = "".join(
        f"""<div class="songs-list-row"><span>{t.name}</span><span>{t.artist}</span>
      <span>{t.album}</span><button aria-label="更多" onclick="window.chosen=this.parentNode;actions.hidden=false">...</button></div>"""
        for t in tracks
    )
    html = f"""<!doctype html><meta charset="utf-8"><main><h1>演示歌单</h1>{rows}</main>
      <div id="actions" role="menu" hidden>
        <button role="menuitem" onclick="document.title='unsafe'">从资料库删除</button>
        <button role="menuitem" id="remove" onclick="window.chosen.remove();actions.hidden=true">从播放列表移除</button>
      </div>"""
    page.route(
        "**/*",
        lambda route: route.fulfill(status=200, content_type="text/html", body=html),
    )
    page.goto(address(target))
    for bad_target, bad_tracks in [
        (Target("p.other", target.name), tracks),
        (target, (a, b, tv, c)),
        (target, tracks[:-1]),
    ]:
        try:
            check_page(page, bad_target, bad_tracks, 2)
        except Stop:
            continue
        raise Stop("错误目标未被拦截")
    stale = prepare(page, target, tracks, 2)
    page.locator("#remove").evaluate("b=>b.textContent='从资料库删除'")
    try:
        stale()
    except Stop:
        pass
    else:
        raise Stop("菜单变更未被拦截")
    if page.title():
        raise Stop("误选资料库菜单")
    page.reload()
    remove = prepare(page, target, tracks, 2)
    remove()
    try:
        remove()
    except Stop:
        pass
    else:
        raise Stop("重复移除未被拦截")
    page.locator("#remove").evaluate("b=>b.textContent='Remove from Playlist'")
    prepare(page, target, (a, b, c), 2)()
    check_page(page, target, (a, c), 1)
    if page.title():
        raise Stop("误选资料库菜单")
