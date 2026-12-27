"""Read-only desktop comparison, independent of playlist creation."""

from collections import Counter
from queue import Empty, Queue
from threading import Thread
from tkinter import StringVar, Toplevel, ttk

from animemusicsync.apple_music.delivery import Target
from animemusicsync.apple_music.difference import Difference, choices, inspect_playlist
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Preview


def show_difference(frame: ttk.Frame, preview: Preview) -> None:
    dialog = Toplevel(frame)
    dialog.title("对比已有歌单 · 只读")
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
    table = ttk.Treeview(body, columns=fields, show="headings", height=13)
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
        text="只读对比。追加位按保留原单、末尾补歌计算。仅原单有的歌曲可能是手动添加的。",
    ).pack(anchor="w", pady=8)
    session = ""
    targets: tuple[Target, ...] = ()
    events: Queue[str | Difference | tuple[str, tuple[Target, ...]]] = Queue()

    def render(diff: Difference) -> None:
        totals = Counter(c.label for c in diff.changes)
        desc = "  ·  ".join(f"{k} {v}" for k, v in totals.items()) or "曲目相同"
        order = "共同录音顺序改变" if diff.reordered else "共同录音顺序不变"
        status.set(f"原单 {len(diff.old)} 首  ·  {desc}  ·  {order}")
        n = len(diff.old)
        for c in diff.changes:
            track = diff.new[c.after - 1] if c.after else diff.old[(c.before or 1) - 1]
            if c.label == "新增":
                n += 1
            pos = n if c.label == "新增" and diff.append_only else ""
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
            events.put(
                choices()
                if target is None
                else inspect_playlist(session, target, preview.recordings)
            )
        except Stop as exc:
            events.put(str(exc))
        except Exception:
            events.put("无法完整读取歌单或目录，请检查登录和网络。")

    def poll() -> None:
        nonlocal session, targets
        if not dialog.winfo_exists():
            return
        try:
            value = events.get_nowait()
        except Empty:
            dialog.after(100, poll)
            return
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
    ttk.Button(panel, text="关闭", command=dialog.destroy).pack(anchor="e")
    Thread(target=work, args=(None,), daemon=True).start()
    poll()
