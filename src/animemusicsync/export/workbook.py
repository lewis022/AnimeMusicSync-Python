"""Offline, cancellable exports. Publish only after the entire file closes."""

import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

from .preview import Preview, public_link

WIDTHS = {
    "概览": [29, 83],
    "歌曲": [14, 40, 12, 35, 40, 25, 13, 13, 40, 19, 15, 12],
    "动画": [14, 48, 16, 12, 14, 18, 16],
    "异常": [15, 38, 13, 32, 24, 42, 14, 12],
    "链接": [42, 38, 12, 22],
    "待补录音": [17, 35, 28, 30, 24, 20, 36, 16],
    "录音核查": [17, 16, 34, 32, 30, 18, 18, 20, 42, 16],
    "用途对照": [17, 32, 11, 13, 32, 32, 13, 20, 15, 16, 46],
    "核查来源": [17, 32, 32, 14, 36, 18],
}
LINKS = {"国区链接", "来源", "作品来源", "资料链接", "日历"}
NUMBERS = {"用途编号", "用途数", "预选用途"}


def workbook(path: Path, p: Preview, progress: Callable[[str], None]) -> None:
    from xlsxwriter import Workbook

    with Workbook(
        str(path),
        {"strings_to_formulas": False, "strings_to_urls": False, "in_memory": True},
    ) as book:
        book.set_properties(
            {"title": "AnimeMusicSync · " + p.period, "created": datetime(2000, 1, 1)}
        )
        title = book.add_format(
            {
                "font_name": "Arial",
                "font_color": "white",
                "bg_color": "#153047",
                "bold": True,
                "font_size": 15,
                "valign": "vcenter",
                "indent": 1,
            }
        )
        head = book.add_format(
            {
                "font_color": "white",
                "bg_color": "#12675F",
                "bold": True,
                "valign": "vcenter",
                "indent": 1,
            }
        )
        styles = [
            book.add_format(
                {
                    "bg_color": bg,
                    "font_color": "#183446",
                    "valign": "vcenter",
                    "text_wrap": True,
                    "indent": 1,
                }
            )
            for bg in ("#FFFFFF", "#EFF6F6")
        ]
        good = book.add_format(
            {
                "bg_color": "#D8F3E7",
                "font_color": "#005C40",
                "align": "center",
                "valign": "vcenter",
                "bold": True,
            }
        )
        warning = book.add_format(
            {
                "bg_color": "#FFF0D8",
                "font_color": "#86430F",
                "align": "center",
                "valign": "vcenter",
            }
        )
        link = book.add_format(
            {
                "font_color": "#146597",
                "underline": True,
                "align": "center",
                "valign": "vcenter",
            }
        )
        for name, table in p.tables.items():
            progress(name)
            sheet = book.add_worksheet(name)
            sheet.hide_gridlines(2)
            sheet.set_tab_color("#BE651D" if name == "异常" else "#16796F")
            sheet.set_landscape()
            sheet.fit_to_pages(1, 0)
            sheet.repeat_rows(0, 1)
            sheet.freeze_panes(2, 0 if name == "概览" else 2)
            sheet.set_row(0, 36)
            sheet.set_row(1, 26)
            sheet.merge_range(
                0,
                0,
                0,
                len(table[0]) - 1,
                f"AnimeMusicSync    /    {p.period}    ·    国区预览    /    {name}",
                title,
            )
            if name != "概览":
                sheet.autofilter(1, 0, len(table), len(table[0]) - 1)
            for j, width in enumerate(WIDTHS[name]):
                sheet.set_column(j, j, width)
                sheet.write_string(1, j, table[0][j], head)
            for i, row in enumerate(table[1:], 2):
                if i % 64 == 0:
                    progress(name)
                lines = max(
                    (
                        len(s.encode("utf-16-le")) // width + 1
                        for s, width in zip(row, WIDTHS[name], strict=True)
                        if not s.startswith("https://")
                    ),
                    default=1,
                )
                sheet.set_row(i, min(390, max(28, 17 * lines + 6)))
                for j, value in enumerate(row):
                    field = table[0][j]
                    style = styles[i % 2]
                    if field in LINKS and public_link(value):
                        if (
                            sheet.write_url(
                                i,
                                j,
                                value,
                                link,
                                "打开国区" if field == "国区链接" else "查看来源",
                            )
                            != 0
                        ):
                            raise ValueError("链接超限")
                    elif (field in NUMBERS or name == "概览") and value.isdecimal():
                        sheet.write_number(i, j, int(value), style)
                    else:
                        if field in ("状态", "核查结果", "原预选", "含试验"):
                            if value in ("预选", "吻合", "命中"):
                                style = good
                            elif value != "未决" or field in ("状态", "核查结果"):
                                style = warning
                        if sheet.write_string(i, j, value, style) != 0:
                            raise ValueError("单元格超限")


def publish(
    path: Path,
    p: Preview,
    *,
    diagnostic: bool = False,
    cancelled: Callable[[], bool] = lambda: False,
    notify: Callable[[str], None] = lambda _: None,
    timeout: float = 60,
) -> None:
    if path.suffix.lower() != (".json" if diagnostic else ".xlsx"):
        raise ValueError("导出扩展名不正确")
    deadline = monotonic() + timeout
    last = ""

    def step(label: str) -> None:
        nonlocal last
        if cancelled():
            raise InterruptedError
        if monotonic() >= deadline:
            raise TimeoutError
        if label != last:
            notify(label)
            last = label

    step("准备导出")
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        if diagnostic:
            temp.write_bytes(p.diagnostics())
        else:
            workbook(temp, p, step)
        step("保存文件")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
