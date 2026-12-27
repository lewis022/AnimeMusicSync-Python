"""Read-only comparison followed by an optional, separately approved append."""

import sys
from collections import Counter
from queue import Empty, Queue
from threading import Thread
from tkinter import StringVar, Toplevel, messagebox, ttk

from animemusicsync.apple_music.append import (
    AppendPlan,
    append_once,
    can_append,
    verify_pending,
)
from animemusicsync.apple_music.delivery import Target
from animemusicsync.apple_music.difference import (
    Change,
    Difference,
    choices,
    inspect_playlist,
)
from animemusicsync.apple_music.edit import action, edit_once
from animemusicsync.apple_music.existing import app_data
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Preview


def show_difference(frame: ttk.Frame, preview: Preview) -> None:
    dialog = Toplevel(frame)
    dialog.title("对比已有歌单")
    dialog.transient(frame.winfo_toplevel())
    dialog.grab_set()
    panel = ttk.Frame(dialog, padding=14)
    panel.pack(fill="both", expand=True)
    ttk.Label(
        panel,
        text=f"{preview.period}  ·  国区预览 {len(preview.recordings)} 首",
        font=("", 16, "bold"),
    ).pack(anchor="w")
    bar = ttk.Frame(panel)
    bar.pack(fill="x", pady=10)
    selector = ttk.Combobox(bar, state="disabled", width=48)
    selector.pack(side="left", expand=True, fill="x", padx=4)
    status = StringVar(value="正在读取当前国区账号的歌单列表…")
    summary = ttk.Label(panel, textvariable=status, wraplength=770)
    summary.pack(anchor="w", pady=5)
    body = ttk.Frame(panel)
    body.pack(fill="both", expand=True)
    fields = ("差异", "原位", "新版", "追加位", "曲名", "艺人", "专辑")
    table = ttk.Treeview(
        body, columns=fields, show="headings", height=13, selectmode="browse"
    )
    for label, width in zip(fields, (102, 55, 55, 65, 184, 140, 195), strict=True):
        table.column(label, width=width, stretch=False)
        table.heading(label, text=label)
    body.columnconfigure(0, weight=1)
    body.rowconfigure(0, weight=1)
    vs = ttk.Scrollbar(body, command=table.yview)
    hs = ttk.Scrollbar(body, orient="horizontal", command=table.xview)
    table.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
    table.grid(row=0, column=0, sticky="nsew")
    vs.grid(row=0, column=1, sticky="ns")
    hs.grid(row=1, column=0, sticky="ew")
    ttk.Label(
        panel,
        text=(
            "Mac 可选中一条「完整版候选」或「仅原单有」进行替换或移除。请留意手动添加的歌曲。"
            if sys.platform == "darwin"
            else "Windows 测试功能：选中一条「完整版候选」或「仅原单有」。更新时请勿操作专用 Chrome。"
        ),
    ).pack(anchor="w", pady=8)
    session = ""
    targets: tuple[Target, ...] = ()
    events: Queue[str | Difference | tuple[str, tuple[Target, ...]]] = Queue()

    plan: AppendPlan | None = None
    writing = False

    def render(diff: Difference) -> None:
        nonlocal plan
        try:
            eligible = can_append(
                app_data() / "Appends", targets[selector.current()], diff
            )
        except (OSError, ValueError, KeyError, TypeError):
            status.set("本机追加记录异常，请先核对歌单。")
            return
        plan = AppendPlan(session, targets[selector.current()], diff)
        if eligible:
            add.configure(text=f"末尾追加 {len(diff.additions)} 首…", state="normal")
        totals = Counter(c.label for c in diff.changes)
        desc = (
            "  ·  ".join(f"{k} {v}" for k, v in totals.items()) or "曲目已齐，无需追加"
        )
        order = "歌单与预览顺序不同" if diff.reordered else "共同录音顺序不变"
        status.set(f"原单 {len(diff.old)} 首  ·  {desc}  ·  {order}")
        n = len(diff.old)
        for c in diff.changes:
            track = diff.new[c.after - 1] if c.after else diff.old[(c.before or 1) - 1]
            if c.label == "新增":
                n += 1
            pos = n if c.label == "新增" and eligible else ""
            table.insert(
                "",
                "end",
                values=(
                    c.label,
                    c.before or "",
                    c.after or "",
                    pos,
                    track.name,
                    track.artist,
                    track.album,
                ),
            )

    def work(target: Target | None) -> None:
        try:
            if target is not None:
                verify_pending(app_data() / "Appends", session, target)
            events.put(
                choices()
                if target is None
                else inspect_playlist(session, target, preview.recordings)
            )
        except Stop as exc:
            events.put(str(exc))
        except Exception:
            events.put("无法完整读取歌单或目录，请检查登录和网络。")

    def selected() -> Change | None:
        rows = table.selection()
        if not plan or len(rows) != 1 or sys.platform not in ("darwin", "win32"):
            return None
        return plan.diff.changes[table.index(rows[0])]

    def highlight(*args: object) -> None:
        change = selected()
        label = action(change) if change else ""
        edit.configure(
            state="normal" if label else "disabled",
            text=(label + "选中曲目…" if label else "替换或移除…"),
        )

    def submit(approved: AppendPlan, change: Change | None) -> None:
        try:
            if change:
                events.put(
                    edit_once(app_data() / "Appends", approved, change, confirmed=True)
                )
                return
            count = append_once(app_data() / "Appends", approved, confirmed=True)
            events.put(f"已回读 {count} 首，原曲和末尾新增曲序均已核实。")
        except Stop as exc:
            events.put(str(exc))
        except Exception:
            events.put("更新结果未核实，请只读对比，禁止重发。")

    def confirm(single: bool = False) -> None:
        nonlocal writing
        approved = plan
        if (
            writing
            or approved is None
            or selector.current() < 0
            or approved.target != targets[selector.current()]
        ):
            return
        n = len(approved.diff.old)
        m = len(approved.diff.additions)
        change = selected() if single else None
        title = "确认末尾追加"
        note = f"保留原有 {n} 首，按表中追加位写入第 {n + 1} 至 {n + m} 首。\n确认追加这 {m} 首吗？"
        if single:
            if change is None or not action(change) or not change.before:
                return
            old = approved.diff.old[change.before - 1]
            title = "确认" + action(change)
            note = f"原第 {change.before} 首  {old.name} · {old.artist}\n{old.album} · {old.duration // 1000} 秒 · {old.id}\n\n"
            if change.after:
                new = approved.diff.new[change.after - 1]
                note += f"新版  {new.name} · {new.artist}\n{new.album} · {new.duration // 1000} 秒 · {new.id}\n\n先将完整版追加至末尾。同步后再对比，另行确认移除原 TV 版。现在追加吗？"
            else:
                note += "此曲可能是手动添加的。确认只从这张歌单移除该曲吗？不会从个人资料库删除。"
        if not messagebox.askyesno(
            title,
            f"{approved.target.name}\n{approved.target.id}\n\n{note}",
            default=messagebox.NO,
            parent=dialog,
        ):
            return
        writing = True
        reset()
        close.configure(state="disabled")
        compare.configure(state="disabled")
        selector.configure(state="disabled")
        status.set("正在复查账号和原曲序，更新后会逐首核对…")
        Thread(target=submit, args=(approved, change), daemon=True).start()
        poll()

    def poll() -> None:
        nonlocal session, targets, writing
        if not dialog.winfo_exists():
            return
        try:
            value = events.get_nowait()
        except Empty:
            dialog.after(100, poll)
            return
        writing = False
        close.configure(state="normal")
        if isinstance(value, str):
            status.set(value)
        elif isinstance(value, Difference):
            render(value)
        else:
            session, targets = value
            selector.configure(values=[f"{t.name}  ·  {t.id}" for t in targets])
            status.set(
                "选择已有歌单后点击对比。"
                if targets
                else "当前账号没有可供对比的歌单。"
            )
        if targets:
            selector.configure(state="readonly")
            compare.configure(state="normal" if selector.current() >= 0 else "disabled")

    def reset(*args: object) -> None:
        nonlocal plan
        plan = None
        highlight()
        add.configure(state="disabled", text="末尾追加…")
        table.delete(*table.get_children())
        status.set("请核对目标歌单，再点击对比。")
        compare.configure(state="normal")

    def start() -> None:
        if selector.current() < 0:
            return
        target = targets[selector.current()]
        reset()
        compare.configure(state="disabled")
        selector.configure(state="disabled")
        status.set("正在逐页读取歌单并核对国区录音…")
        Thread(target=work, args=(target,), daemon=True).start()
        poll()

    selector.bind("<<ComboboxSelected>>", reset)
    compare = ttk.Button(bar, text="只读对比", command=start, state="disabled")
    compare.pack(side="left")

    def dismiss() -> None:
        if not writing:
            dialog.destroy()

    dialog.protocol("WM_DELETE_WINDOW", dismiss)
    actions = ttk.Frame(panel)
    actions.pack(fill="x")
    close = ttk.Button(actions, text="关闭", command=dismiss)
    close.pack(side="right")
    add = ttk.Button(actions, text="末尾追加…", command=confirm, state="disabled")
    add.pack(side="right", padx=8)
    edit = ttk.Button(
        actions, text="替换或移除…", command=lambda: confirm(True), state="disabled"
    )
    if sys.platform in ("darwin", "win32"):
        edit.pack(side="right", padx=8)
    table.bind("<<TreeviewSelect>>", highlight)
    Thread(target=work, args=(None,), daemon=True).start()
    poll()
