"""Confirm an immutable list before submitting it from the desktop."""

from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from tkinter import StringVar, Toplevel, messagebox, ttk

from animemusicsync.apple_music.delivery import (
    Plan,
    Target,
    deliver,
    destinations,
    location,
)
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Preview


def show(frame: ttk.Frame, preview: Preview) -> None:
    home = Path.home() / "Library/Application Support/AnimeMusicSync/Deliveries"
    dialog = Toplevel(frame)
    dialog.title("创建 Apple Music 歌单")
    dialog.transient(frame.winfo_toplevel())
    dialog.grab_set()
    panel = ttk.Frame(dialog, padding=16)
    panel.pack(fill="both", expand=True)
    tracks = preview.recordings
    year, season = preview.period.split("-")
    month = {"spring": 4, "summer": 7, "fall": 10, "winter": 1}[season]
    title = StringVar(value=f"{year}年{month}月新番")
    status = StringVar(value="正在核对国区登录和可用文件夹…")
    ttk.Label(
        panel,
        text=f"{preview.period}   ·   国区   ·   不公开   ·   按以下顺序创建，共 {len(tracks)} 首",
        font=("", 16, "bold"),
    ).pack(anchor="w")
    config = ttk.Frame(panel)
    config.pack(fill="x", pady=12)
    name = ttk.Entry(config, textvariable=title, width=28)
    where = ttk.Combobox(config, state="disabled", width=22)
    for widget in (
        ttk.Label(config, text="歌单名称"),
        name,
        ttk.Label(config, text="保存位置"),
        where,
    ):
        widget.pack(side="left", padx=4)
    box = ttk.Frame(panel)
    box.pack(fill="both", expand=True)
    fields = ("序号", "曲名", "演唱", "专辑")
    table = ttk.Treeview(box, columns=fields, show="headings", height=13)
    for label, width in zip(fields, (55, 265, 180, 235), strict=True):
        table.heading(label, text=label)
        table.column(label, width=width)
    for i, t in enumerate(tracks, 1):
        table.insert("", "end", values=(i, t.name, t.artist, t.album))
    scroll = ttk.Scrollbar(box, command=table.yview)
    table.configure(yscrollcommand=scroll.set)
    scroll.pack(side="right", fill="y")
    table.pack(fill="both", expand=True)
    ttk.Label(panel, textvariable=status, wraplength=710).pack(anchor="w", pady=10)
    events: Queue[str | tuple[str, tuple[Target, ...]]] = Queue()
    session = ""
    targets: tuple[Target, ...] = ()
    busy = True

    def close() -> None:
        if not busy:
            dialog.destroy()

    def pending() -> bool:
        if not targets:
            return False
        plan = Plan(
            preview.period,
            title.get().strip(),
            targets[where.current()],
            tracks,
            session,
        )
        return (location(home, plan) / "operation.json").exists()

    def refresh(*args: str) -> None:
        if targets and not busy:
            submit.configure(
                text="只读核对" if pending() else "确认创建…", state="normal"
            )

    def worker(plan: Plan | None, confirmed: bool) -> None:
        try:
            events.put(
                destinations()
                if plan is None
                else deliver(home, plan, confirmed=confirmed)
            )
        except Stop as exc:
            events.put(str(exc))
        except Exception:
            events.put("无法确认结果，请检查本机权限和网络。若已提交，请保持原名核对。")

    def poll() -> None:
        nonlocal targets, session, busy
        try:
            result = events.get_nowait()
        except Empty:
            dialog.after(100, poll)
            return
        busy = False
        cancel.configure(state="normal")
        if isinstance(result, str):
            status.set(result)
        else:
            session, targets = result
            names = [t.name for t in targets]
            where.configure(values=names)
            where.current(names.index("anime_song") if "anime_song" in names else 0)
            status.set("请选择已有位置。同名文件夹已隐藏。不会更新或删除现有歌单。")
        if targets:
            where.configure(state="readonly")
            name.configure(state="normal")
            refresh()

    def start() -> None:
        nonlocal busy
        if busy or not targets:
            return
        plan = Plan(
            preview.period,
            title.get().strip(),
            targets[where.current()],
            tracks,
            session,
        )
        try:
            plan.approval()
        except Stop as exc:
            status.set(str(exc))
            return
        create = not pending()
        if create and not messagebox.askyesno(
            "确认写入 Apple Music",
            f"在当前国区账号的「{plan.folder.name}」中创建不公开歌单「{plan.title}」？\n\n按窗口所列顺序写入 {len(tracks)} 首。\n描述为 {plan.description}",
            parent=dialog,
            default="no",
        ):
            status.set("已取消，未创建歌单。")
            return
        busy = True
        for button in (name, where, submit, cancel):
            button.configure(state="disabled")
        status.set("正在检查并创建歌单，随后核对曲序…" if create else "正在只读核对…")
        Thread(target=worker, args=(plan, create), daemon=True).start()
        poll()

    dialog.protocol("WM_DELETE_WINDOW", close)
    cancel = ttk.Button(panel, text="关闭", command=close, state="disabled")
    submit = ttk.Button(panel, text="确认创建…", command=start, state="disabled")
    submit.pack(side="right")
    cancel.pack(side="right", padx=8)
    title.trace_add("write", refresh)
    Thread(target=worker, args=(None, False), daemon=True).start()
    poll()
