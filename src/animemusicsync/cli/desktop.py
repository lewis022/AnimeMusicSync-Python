import os
import sys
from functools import partial
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from tkinter import Tk, messagebox, ttk

from animemusicsync.apple_music.browser import authorize
from animemusicsync.apple_music.existing import (
    check_existing,
    isolate_desktop,
    local_folders,
    login_desktop,
    logout_desktop,
    provider_login,
)
from animemusicsync.apple_music.session import Accounts, Stop
from animemusicsync.cli.review import mount
from animemusicsync.policy import AuthEvent
from animemusicsync.storage.vault import SystemVault

OPTIONS = (
    "查看独立授权状态",
    "登录或切换账号",
    "核验国区及根目录",
    "退出并清除本应用授权",
)
MCP = "检查本应用登录及国区文件夹"
LOGIN = "登录 Apple Music（专用 Chrome）"
SWITCH = "退出当前账号并重新登录或换号"
LOGOUT = "退出并清除专用 Chrome 授权"
LOCAL = "检查 Mac 音乐本地目录"


def choices() -> tuple[str, ...]:
    options = (LOGIN, MCP, SWITCH, LOGOUT) + (
        (LOCAL,) if sys.platform == "darwin" else ()
    )
    return options + (OPTIONS if os.getenv("ANIMEMUSICSYNC_DEVELOPER_TOKEN") else ())


def perform(choice: str) -> str:
    if choice in (SWITCH, LOGOUT):
        result = logout_desktop()
        return login_desktop() if choice == SWITCH else result
    if choice == LOGIN:
        return login_desktop()
    if choice == MCP:
        return check_existing()
    if choice == LOCAL and sys.platform == "darwin":
        return local_folders()
    vault = SystemVault()
    accounts = Accounts(vault, authorize)
    if choice == OPTIONS[3]:
        accounts.end(AuthEvent.LOGOUT)
        return "本应用授权已清除，原歌单不受影响"
    if choice != OPTIONS[1] and vault.read() is None:
        return "尚未登录，请选择登录或切换账号"
    return accounts.check(
        os.environ.get("ANIMEMUSICSYNC_DEVELOPER_TOKEN", ""),
        switch=choice == OPTIONS[1],
        folders=choice == OPTIONS[2],
    )


def main() -> None:
    if sys.platform == "win32":
        from animemusicsync.cli.windows_temp import configure_temp

        try:
            configure_temp(Path(os.environ.get("LOCALAPPDATA", "")))
        except OSError:
            messagebox.showerror(
                "AnimeMusicSync",
                "无法创建临时文件。请检查系统盘空间和当前用户对本地应用数据目录的写入权限。",
            )
            raise SystemExit(2) from None
    if sys.platform in ("darwin", "win32"):
        isolate_desktop(Path.home())
        if "--provider-login" in sys.argv:
            raise SystemExit(provider_login())
    if sys.argv[1:2] == ["--verify-playlist"] and len(sys.argv) == 3:
        from animemusicsync.apple_music.readback import verify

        try:
            raise SystemExit(verify(Path(sys.argv[2])))
        except Stop as error:
            if sys.stderr:
                print(str(error), file=sys.stderr)
            raise SystemExit(2) from None
    if sys.argv[1:2] == ["--offline-quarter"] and len(sys.argv) == 5:
        from animemusicsync.cli.seasonal import prepare

        prepare(
            Path(sys.argv[2]),
            int(sys.argv[3]),
            int(sys.argv[4]),
            lambda _: None,
            offline=True,
        )
        return
    if "--check-existing" in sys.argv:
        try:
            message = perform(MCP)
            if sys.stdout:
                print(message)
        except Stop as error:
            if sys.stderr:
                print(str(error), file=sys.stderr)
            raise SystemExit(2) from None
        return
    window = Tk()
    window.title("AnimeMusicSync · 动画歌曲")
    window.geometry("1000x650")
    window.minsize(760, 520)
    menu = ttk.Notebook(window)
    menu.pack(fill="both", expand=True, padx=12, pady=12)
    review = ttk.Frame(menu, padding=12)
    frame = ttk.Frame(menu, padding=18)
    menu.add(review, text="季度预览")
    menu.add(frame, text="账号管理")
    root = (
        Path(__file__).resolve().parents[3] / "reports"
        if not getattr(sys, "frozen", False)
        else None
    )
    # Only auto-open adjacent data inside this project's local development build.
    if root is None and sys.platform == "darwin":
        bundle = Path(sys.executable).resolve().parents[2]
        if bundle.parent.parts[-3:] == (".cache", "py05", "dist"):
            local = bundle.parents[3] / "reports"
            if (local / "py04/summary.json").is_file():
                root = local
    if "--reports" in sys.argv:
        root = Path(sys.argv[sys.argv.index("--reports") + 1])
    mount(review, root)
    if "--verify-menu" in sys.argv or "--first-login" in sys.argv:
        menu.select(frame)  # type: ignore[no-untyped-call]
    ttk.Label(frame, text="Apple Music · 账号管理", font=("", 17, "bold")).pack(pady=8)
    status = ttk.Label(
        frame,
        text="登录状态保存在本机专用目录。关闭窗口保留登录，不改动原有账号或歌单。",
        wraplength=340,
    )
    status.pack(pady=10)
    results: Queue[str] = Queue()
    buttons: list[ttk.Button] = []

    login_pending = False

    def close_window() -> None:
        if window.grab_current() is not None:  # type: ignore[no-untyped-call]
            window.bell()
            return
        if login_pending:
            status.configure(
                text="登录尚未结束，请先在专用 Chrome 完成或取消登录，再关闭此窗口。"
            )
            return
        window.destroy()

    window.protocol("WM_DELETE_WINDOW", close_window)
    if sys.platform == "darwin":
        window.createcommand("tk::mac::Quit", close_window)

    def work(choice: str) -> None:
        try:
            results.put(perform(choice))
        except Stop as error:
            results.put(str(error))
        except Exception:
            results.put("无法确认操作结果，请检查系统凭据权限或网络")

    def poll() -> None:
        nonlocal login_pending
        try:
            status.configure(text=results.get_nowait())
        except Empty:
            window.after(150, poll)
            return
        login_pending = False
        menu.tab(review, state="normal")  # type: ignore[no-untyped-call]
        for b in buttons:
            b.configure(state="normal")

    def start(choice: str) -> None:
        nonlocal login_pending
        if login_pending:
            return
        if choice in (SWITCH, LOGOUT) and not messagebox.askyesno(
            "退出本应用账号",
            "将清除本应用专用 Chrome 的登录和浏览数据，取消新登录也无法恢复。不会删除歌单。是否继续？",
            default="no",
        ):
            return
        if choice == OPTIONS[3] and not messagebox.askyesno(
            "退出账号", "清除此程序保存的本地授权？"
        ):
            return
        menu.tab(review, state="disabled")  # type: ignore[no-untyped-call]
        login_pending = choice in (LOGIN, SWITCH)
        for b in buttons:
            b.configure(state="disabled")
        status.configure(
            text="请在专用 Chrome 登录，完成后页面会自动关闭。最多等待 10 分钟。"
            if login_pending
            else "正在检查…"
        )
        Thread(target=work, args=(choice,), daemon=True).start()
        poll()

    for label in choices():
        button = ttk.Button(frame, text=label, width=32, command=partial(start, label))
        button.pack(pady=4)
        buttons.append(button)
    if "--smoke" in sys.argv:
        from animemusicsync.cli.seasonal import rules_directory, verified_credits

        if not verified_credits(rules_directory()):
            raise RuntimeError("打包缺少署名补证")
        window.update()
        if root:
            from tempfile import TemporaryDirectory
            from zipfile import ZipFile

            from animemusicsync.export.preview import load_preview
            from animemusicsync.export.workbook import publish

            with TemporaryDirectory() as temp:
                path = Path(temp) / "preview.xlsx"
                publish(path, load_preview(root))
                with ZipFile(path) as archive:
                    if (
                        archive.testzip()
                        or "xl/worksheets/sheet5.xml" not in archive.namelist()
                    ):
                        raise RuntimeError("工作簿损坏")
            if not any(
                isinstance(w, ttk.Notebook) and len(w.winfo_children()) == 5
                for w in review.winfo_children()
            ):
                raise RuntimeError("预览未加载")
            if not any(
                isinstance(b, ttk.Button)
                and b.cget("text") == "创建 Apple Music 歌单…"
                and ("disabled" not in b.state()) == bool(load_preview(root).recordings)
                for row in review.winfo_children()
                for b in row.winfo_children()
            ):
                raise RuntimeError("创建歌单入口状态错误")
        if sys.platform == "win32":
            from tempfile import TemporaryDirectory
            from zipfile import ZipFile

            from animemusicsync.apple_music.existing import windows_smoke
            from animemusicsync.export.preview import Preview
            from animemusicsync.export.workbook import publish

            windows_smoke()
            with TemporaryDirectory() as temp:
                sample = Path(temp) / "测试.xlsx"
                publish(
                    sample,
                    Preview(
                        "2021-spring", {"概览": [["项目", "数量"], ["测试", "1"]]}, {}
                    ),
                )
                with ZipFile(sample) as archive:
                    if (
                        archive.testzip()
                        or "xl/worksheets/sheet1.xml" not in archive.namelist()
                    ):
                        raise RuntimeError("Windows 导出失败")
            if (
                LOGIN not in choices()
                or LOCAL in choices()
                or not any(
                    isinstance(b, ttk.Button)
                    and b.cget("text") == "创建 Apple Music 歌单…"
                    and row.winfo_ismapped()
                    for row in review.winfo_children()
                    for b in row.winfo_children()
                )
            ):
                raise RuntimeError("Windows 菜单异常")
        SystemVault()
        if not window.winfo_ismapped() or len(buttons) != len(choices()):
            raise RuntimeError("菜单启动失败")
        login_pending = True
        window.tk.call(window.protocol("WM_DELETE_WINDOW"))
        if sys.platform == "darwin":
            window.tk.call("tk::mac::Quit")
        if not window.winfo_exists():
            raise RuntimeError("登录中关窗保护失效")
        login_pending = False
        window.after(200, close_window)
    if "--verify-menu" in sys.argv:
        window.after(200, buttons[choices().index(MCP)].invoke)
    if "--first-login" in sys.argv and sys.platform in ("darwin", "win32"):
        window.after(250, partial(start, LOGIN))
    window.mainloop()


if __name__ == "__main__":
    main()
