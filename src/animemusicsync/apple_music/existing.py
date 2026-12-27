"""Explicit read-only use of the user's existing applemusic-mcp account."""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from animemusicsync.policy import storefront

from .session import FOLDERS, REGION, Stop, read_id


def app_data(home: Path | None = None) -> Path:
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        if not local.is_absolute():
            raise Stop("未找到 Windows 本地应用目录")
        return local / "AnimeMusicSync"
    return (home or Path.home()) / "Library/Application Support/AnimeMusicSync"


def private_provider() -> None:
    """MCP 0.23.0 secret_set otherwise deletes shared keychain entries on Mac."""
    from applemusic_mcp import auth

    base = app_data() / "PY02"
    if (
        sys.platform not in ("darwin", "win32")
        or base.resolve() != base
        or auth.get_config_dir().resolve() != base / ".config" / "applemusic-mcp"
        or not hasattr(auth, "_keyring")
    ):
        raise Stop("未确认专用授权目录，已停止")
    if sys.platform == "win32":
        from animemusicsync.storage.vault import system_backend

        if auth._keyring is None or not hasattr(auth, "_KEYRING_SERVICE"):
            raise Stop("Windows 凭据管理器不可用")
        auth._KEYRING_SERVICE = "org.animemusicsync.desktop.mcp"
        auth._keyring.set_keyring(system_backend("win32"))
    else:
        auth._keyring = None


def cn_headers(fetch: Callable[[str, dict[str, str]], str] = read_id) -> dict[str, str]:
    if sys.platform == "win32" or (
        sys.platform == "darwin" and os.environ.get("APPLEMUSIC_MCP_HOME")
    ):
        private_provider()
    from applemusic_mcp.auth import has_user_token
    from applemusic_mcp.server import get_headers

    if not has_user_token():
        raise Stop("没有已登录的 MCP 账号。此检查不发起登录。")
    try:
        headers = get_headers()
    except Exception:
        raise Stop("MCP 授权暂不可用，未清除旧登录") from None
    region = fetch(REGION, headers)
    try:
        storefront(region)
    except ValueError:
        raise Stop("MCP 账号不是国区，未访问资料库") from None
    return dict(headers)


def check_existing(fetch: Callable[[str, dict[str, str]], str] = read_id) -> str:
    headers = cn_headers(fetch)
    folders = fetch(FOLDERS, headers)
    if folders == "empty":
        return "MCP 国区授权有效，文件夹列表为空。未导入账号。"
    if folders == "no_children":
        return "国区授权有效，文件夹列表可读，抽查的文件夹暂无子项。"
    if folders != "children":
        raise Stop("文件夹列表未确认")
    return "国区授权有效，文件夹列表可读，已核验子项。"


def local_folders() -> str:
    from applemusic_mcp.applescript import get_folder_tree

    ok, _ = get_folder_tree()
    if not ok:
        raise Stop("本地目录未确认，请核对 Music 自动化权限")
    return "Music 本地目录可读。未核验云端账号和地区。"


def isolate_desktop(home: Path) -> Path:
    """Select only app-local storage before importing the provider."""
    if sys.platform not in ("darwin", "win32") or "applemusic_mcp" in sys.modules:
        raise Stop("无法保证登录隔离，请重新启动程序")
    parent = app_data(home).parent
    folder = parent / "AnimeMusicSync" / "PY02"
    if folder.resolve() != parent.resolve() / "AnimeMusicSync" / "PY02":
        raise Stop("专用目录不能指向其他位置")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.name == "posix":
        folder.chmod(0o700)
    for key in (
        "APPLEMUSIC_NO_KEYRING",
        "APPLEMUSIC_USER_TOKEN",
        "APPLEMUSIC_CONFIG_DIR",
        "APPLEMUSIC_CACHE_DIR",
        "APPLEMUSIC_DATA_DIR",
        "APPLEMUSIC_BROWSER_NO_SANDBOX",
    ):
        os.environ.pop(key, None)
    os.environ["APPLEMUSIC_MCP_HOME"] = str(folder)
    return folder


def login_desktop() -> str:
    """Use the packaged provider's interactive login in a dedicated process."""
    if sys.platform not in ("darwin", "win32") or not getattr(sys, "frozen", False):
        raise Stop("请使用独立程序")
    if sys.platform == "win32":
        if not any(
            (Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe").is_file()
            for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if os.environ.get(key)
        ):
            raise Stop("请先安装 Google Chrome，再登录 Apple Music")
    elif not Path("/Applications/Google Chrome.app").is_dir():
        raise Stop("本机未找到 Chrome，未启动登录")
    result = subprocess.run(
        [sys.executable, "--provider-login"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=690,
    )
    if result.returncode != 0:
        raise Stop("未完成登录，请检查专用 Chrome 窗口后重试")
    return check_existing()


def provider_login() -> int:
    private_provider()
    from applemusic_mcp import browser, cli

    browser.BROWSE_URL = "https://music.apple.com/cn/browse"
    return int(cli.cmd_login(argparse.Namespace(chrome=True, safari=False, dev=False)))


def logout_desktop() -> str:
    """Called only after explicit confirmation in the isolated desktop menu."""
    private_provider()
    from applemusic_mcp import auth, browser, cli, paths

    base = app_data() / "PY02"
    profile = base / ".applemusic-mcp" / "chrome"
    config = base / ".config" / "applemusic-mcp"
    if (
        sys.platform not in ("darwin", "win32")
        or base.resolve() != base
        or paths.config_dir().resolve() != config
        or auth.get_config_dir().resolve() != config
        or browser.PROFILE_DIR.resolve() != profile
        or os.environ.get("APPLEMUSIC_USER_TOKEN")
    ):
        raise Stop("授权目录未隔离，取消退出")
    if (profile / "SingletonLock").is_symlink():
        raise Stop("请先关闭专用登录窗口")
    if (
        cli.cmd_logout(argparse.Namespace()) != 0
        or auth.has_user_token()
        or profile.exists()
    ):
        raise Stop("无法确认退出，未启动其他账号登录")
    return "本应用的登录已清除，Apple Music 歌单未改动。"


def windows_smoke() -> None:
    """Exercise the frozen browser driver without opening Apple Music."""
    private_provider()
    from applemusic_mcp import auth, browser, cli, server
    from playwright.sync_api import sync_playwright  # type: ignore[import-not-found]

    if (
        not callable(cli.cmd_login)
        or not callable(server.get_headers)
        or browser.PROFILE_DIR.resolve() != app_data() / "PY02/.applemusic-mcp/chrome"
        or not auth._keyring_ok()
        or auth._KEYRING_SERVICE == "applemusic-mcp"
    ):
        raise Stop("Windows 登录组件未隔离")
    with sync_playwright() as driver:
        if driver.chromium.name != "chromium":
            raise Stop("浏览器驱动异常")
        if "--smoke-chrome" in sys.argv:
            from tempfile import TemporaryDirectory

            with TemporaryDirectory() as temp:
                context = driver.chromium.launch_persistent_context(
                    temp,
                    channel="chrome",
                    headless=True,
                    chromium_sandbox=True,
                    offline=True,
                )
                try:
                    page = context.new_page()
                    page.set_content("<title>登录组件测试</title>")
                    if page.title() != "登录组件测试":
                        raise Stop("Chrome 本地页面异常")
                    from .web_smoke import smoke

                    smoke(context.new_page())
                finally:
                    context.close()
