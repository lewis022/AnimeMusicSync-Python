"""Explicit read-only use of the user's existing applemusic-mcp account."""

import argparse
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from animemusicsync.policy import storefront

from .session import FOLDERS, REGION, Stop, read_id


def private_mac_provider() -> None:
    """MCP 0.23.0 secret_set otherwise deletes shared keychain entries on Mac."""
    from applemusic_mcp import auth

    base = Path.home() / "Library" / "Application Support" / "AnimeMusicSync" / "PY02"
    if (
        sys.platform != "darwin"
        or base.resolve() != base
        or auth.get_config_dir().resolve() != base / ".config" / "applemusic-mcp"
        or not hasattr(auth, "_keyring")
    ):
        raise Stop("未确认 Mac 专用授权目录，已停止")
    auth._keyring = None


def cn_headers(fetch: Callable[[str, dict[str, str]], str] = read_id) -> dict[str, str]:
    if sys.platform == "darwin" and os.environ.get("APPLEMUSIC_MCP_HOME"):
        private_mac_provider()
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


def isolate_mac(home: Path) -> Path:
    """Select only app-local storage before importing the provider."""
    if sys.platform != "darwin" or "applemusic_mcp" in sys.modules:
        raise Stop("无法保证登录隔离，请重新启动 Mac 程序")
    parent = home / "Library" / "Application Support"
    folder = parent / "AnimeMusicSync" / "PY02"
    if folder.resolve() != parent.resolve() / "AnimeMusicSync" / "PY02":
        raise Stop("专用目录不能指向其他位置")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    folder.chmod(0o700)
    for key in (
        "APPLEMUSIC_USER_TOKEN",
        "APPLEMUSIC_CONFIG_DIR",
        "APPLEMUSIC_CACHE_DIR",
        "APPLEMUSIC_DATA_DIR",
        "APPLEMUSIC_BROWSER_NO_SANDBOX",
    ):
        os.environ.pop(key, None)
    os.environ["APPLEMUSIC_MCP_HOME"] = str(folder)
    return folder


def login_mac() -> str:
    """Use the packaged provider's interactive login in a dedicated process."""
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        raise Stop("请使用 Mac 独立程序")
    if not Path("/Applications/Google Chrome.app").is_dir():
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
    private_mac_provider()
    from applemusic_mcp import browser, cli

    browser.BROWSE_URL = "https://music.apple.com/cn/browse"
    return int(cli.cmd_login(argparse.Namespace(chrome=True, safari=False, dev=False)))


def logout_mac() -> str:
    """Called only after explicit confirmation in the isolated Mac menu."""
    from applemusic_mcp import auth, browser, cli, paths

    base = Path.home() / "Library" / "Application Support" / "AnimeMusicSync" / "PY02"
    profile = base / ".applemusic-mcp" / "chrome"
    config = base / ".config" / "applemusic-mcp"
    if (
        sys.platform != "darwin"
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
