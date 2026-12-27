"""Desktop review of local reports. Explicit approval required for creation."""

import sys
from datetime import date
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from tkinter import BooleanVar, StringVar, filedialog, ttk

from animemusicsync.apple_music.existing import app_data
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.difference import show_difference
from animemusicsync.cli.playlist import show
from animemusicsync.cli.seasonal import prepare
from animemusicsync.export.preview import Preview, load_preview
from animemusicsync.export.workbook import publish


def mount(frame: ttk.Frame, root: Path | None) -> None:
    preview: Preview | None = None
    status = StringVar(
        value="先在账号管理中登录国区 Apple Music，再选择季度生成预览。也可打开本地报告。"
    )
    detail = BooleanVar()
    log = StringVar()
    summary = StringVar(value="季度报告   ·   预览后可创建歌单")
    ttk.Label(frame, textvariable=summary, font=("", 16, "bold")).pack(
        anchor="w", pady=8
    )
    bar = ttk.Frame(frame)
    if sys.platform in ("darwin", "win32"):
        bar.pack(fill="x", pady=4)
    now = date.today()
    year = ttk.Combobox(
        bar,
        values=tuple(str(y) for y in range(now.year, 1962, -1)),
        width=7,
        state="readonly",
    )
    year.current(0)
    month = ttk.Combobox(bar, values=("1", "4", "7", "10"), width=4, state="readonly")
    month.current((now.month - 1) // 3)
    fetch_events: Queue[tuple[bool, str, Path | None]] = Queue()

    def worker(y: int, m: int) -> None:
        home = app_data() / "Seasons"
        try:
            path = prepare(
                home, y, m, lambda text: fetch_events.put((False, text, None))
            )
        except Stop as exc:
            fetch_events.put((True, str(exc), None))
        except Exception:
            message = (
                "来源已暂停，请稍后按说明恢复"
                if (home / "raw/STOP").exists()
                else "未完成，请检查网络、季度资料和目录权限。可稍后手动继续。"
            )
            fetch_events.put((True, message, None))
        else:
            fetch_events.put((True, "", path))

    def watch() -> None:
        while True:
            try:
                done, text, path = fetch_events.get_nowait()
            except Empty:
                frame.after(150, watch)
                return
            status.set(text)
            if done:
                for b in (folder, generate):
                    b.configure(state="normal")
                for box in (year, month):
                    box.configure(state="readonly")
                if path:
                    render(path)
                return

    def start() -> None:
        nonlocal preview
        preview = None
        for child in tabs.winfo_children():
            child.destroy()
        for widget in (year, month, generate, folder, excel, diagnose, create, diff):
            widget.configure(state="disabled")
        log.set("")
        summary.set(f"{year.get()} 年 {month.get()} 月   ·   正在准备季度预览")
        Thread(
            target=worker, args=(int(year.get()), int(month.get())), daemon=True
        ).start()
        watch()

    generate = ttk.Button(bar, text="生成季度预览", command=start)
    create = ttk.Button(
        bar,
        text="创建 Apple Music 歌单…",
        state="disabled",
        command=lambda: (
            show(frame, preview) if preview and preview.recordings else None
        ),
    )
    diff = ttk.Button(
        bar,
        text="对比已有歌单…",
        state="disabled",
        command=lambda: (
            show_difference(frame, preview) if preview and preview.recordings else None
        ),
    )
    for item in (
        year,
        ttk.Label(bar, text="年"),
        month,
        ttk.Label(bar, text="月"),
        generate,
        create,
        diff,
    ):
        item.pack(side="left", padx=3)
    tools = ttk.Frame(frame)
    tools.pack(fill="x", pady=6)
    tabs = ttk.Notebook(frame)
    tabs.pack(fill="both", expand=True, pady=6)
    ttk.Label(frame, textvariable=status).pack(anchor="w")
    ttk.Label(frame, textvariable=log).pack(anchor="w")
    cancel = Event()
    events: Queue[tuple[bool, str]] = Queue()
    stages: list[str] = []

    def render(path: Path) -> None:
        nonlocal preview
        for child in tabs.winfo_children():
            child.destroy()
        preview = None
        log.set("")
        summary.set("季度报告   ·   预览后可创建歌单")
        for b in (excel, diagnose, create, diff):
            b.configure(state="disabled")
        try:
            preview = load_preview(path)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            status.set("报告不完整或不一致，请选择同一季度的 reports 文件夹。")
            return
        for b in (excel, diagnose):
            b.configure(state="normal")
        if preview.recordings:
            create.configure(state="normal")
            diff.configure(state="normal")
        c = preview.counts
        summary.set(
            f"{preview.period}   ·   国区预览     {c['预选涉及动画']} 部预选动画   /   {c['去重录音']} 个录音   /   {c['预选']} 条预选用途"
        )
        for name, table in preview.tables.items():
            panel = ttk.Frame(tabs)
            tabs.add(panel, text="  " + name + "  ")
            fields = table[0]
            view = ttk.Treeview(panel, columns=fields, show="headings", height=16)
            for field in fields:
                view.heading(field, text=field)
                width = (
                    570
                    if field == "结果"
                    else 250
                    if field in ("动画", "曲名", "演唱", "详情", "专辑", "资料链接")
                    else 110
                )
                view.column(field, width=width, stretch=False)
            view.tag_configure("alternate", background="#e1f0f1", foreground="#17334b")
            for index, row in enumerate(table[1:]):
                view.insert(
                    "", "end", values=row, tags=("alternate",) if index % 2 else ()
                )
            vs = ttk.Scrollbar(panel, orient="vertical", command=view.yview)
            hs = ttk.Scrollbar(panel, orient="horizontal", command=view.xview)
            view.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
            panel.rowconfigure(0, weight=1)
            panel.columnconfigure(0, weight=1)
            view.grid(row=0, column=0, sticky="nsew")
            vs.grid(row=0, column=1, sticky="ns")
            hs.grid(row=1, column=0, sticky="ew")
        status.set(
            f"加载完成   ·   未匹配 {c['未匹配']}   ·   存疑 {c['存疑']}   ·   隔离 {c['隔离']}   ·   待补动画 {c['待补动画']}"
        )

    def choose() -> None:
        directory = filedialog.askdirectory(
            title="选择包含 py03、py04 的 reports 文件夹"
        )
        if directory:
            render(Path(directory))

    def export(data: Preview, path: Path, diagnostic: bool) -> None:
        try:
            publish(
                path,
                data,
                diagnostic=diagnostic,
                cancelled=cancel.is_set,
                notify=lambda label: events.put((False, label)),
            )
            result = (
                "已导出脱敏诊断，仅含季度、地区、阶段和汇总数量。"
                if diagnostic
                else "工作簿已导出，共 5 张表。"
            )
        except InterruptedError:
            result = "已取消，原文件未改动。"
        except TimeoutError:
            result = "导出超时，原文件未改动。"
        except Exception:
            result = "导出失败，请检查文件是否被占用或目录是否可写。"
        events.put((True, result))

    def poll() -> None:
        while True:
            try:
                done, text = events.get_nowait()
            except Empty:
                frame.after(60, poll)
                return
            status.set(text)
            if done:
                for b in (folder, excel, diagnose, generate):
                    b.configure(state="normal")
                if preview and preview.recordings:
                    create.configure(state="normal")
                    diff.configure(state="normal")
                stop.configure(state="disabled")
                return
            stages.append(text)
            show_log()

    def show_log() -> None:
        log.set(" → ".join(stages) if detail.get() else "")

    def save(diagnostic: bool) -> None:
        if not preview or "disabled" in excel.state():
            return
        suffix = ".json" if diagnostic else ".xlsx"
        title = "导出脱敏诊断" if diagnostic else "导出季度工作簿"
        target = filedialog.asksaveasfilename(
            title=title,
            defaultextension=suffix,
            initialfile=title[2:] + "-" + preview.period + suffix,
            filetypes=[(title, "*" + suffix)],
        )
        if not target:
            status.set("已取消，未写入文件。")
            return
        for b in (folder, excel, diagnose, generate):
            b.configure(state="disabled")
        create.configure(state="disabled")
        diff.configure(state="disabled")
        stop.configure(state="normal")
        cancel.clear()
        stages.clear()
        show_log()
        Thread(
            target=export, args=(preview, Path(target), diagnostic), daemon=True
        ).start()
        poll()

    folder = ttk.Button(tools, text="打开季度报告", command=choose)
    excel = ttk.Button(
        tools, text="导出 Excel", command=lambda: save(False), state="disabled"
    )
    diagnose = ttk.Button(
        tools, text="导出脱敏诊断", command=lambda: save(True), state="disabled"
    )
    stop = ttk.Button(tools, text="取消导出", command=cancel.set, state="disabled")
    for button in (folder, excel, diagnose, stop):
        button.pack(side="left", padx=3)
    ttk.Checkbutton(tools, text="详细进度", variable=detail, command=show_log).pack(
        side="right"
    )
    if root:
        render(root)
