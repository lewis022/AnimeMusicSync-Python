"""Collect anime opening and ending themes with optional Apple Music sync."""
import argparse
import re
import sys
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SEASONS = ("winter", "spring", "summer", "fall")


def quarter(value):
    text = value.strip().lower()
    match = re.fullmatch(r"([1-9][0-9]{3})[- 年]?(冬|春|夏|秋|winter|spring|summer|fall)季?", text)
    if not match or match[1] == "9999":
        raise argparse.ArgumentTypeError("请输入年份和季节，例如 2025冬 或 2025-winter")
    season = match[2]
    if season in "冬春夏秋":
        season = SEASONS["冬春夏秋".index(season)]
    return f"{match[1]}-{season}"


def main():
    parser = argparse.ArgumentParser(description="按季度采集日本动画 OP / ED，生成网页与表格。")
    parser.add_argument("period", nargs="?", type=quarter, help="例如 2025冬 或 2025-winter")
    parser.add_argument("--open", action="store_true", help="生成后用浏览器打开本地清单")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--collect-only", action="store_true", help="只生成清单，不连接 Apple Music")
    mode.add_argument("--apple", action="store_true", help="启用 Apple Music，缺少依赖时报错")
    parser.add_argument("--playlist", help="指定目标歌单的完整名称，默认按季度命名")
    args = parser.parse_args()
    if args.playlist is not None and (args.collect_only or not args.playlist.strip() or not args.playlist.isprintable()):
        parser.error("请提供有效的 Apple Music 歌单名，并移除 --collect-only")
    period = args.period
    while not period:
        try:
            period = quarter(input("想查哪一季？输入年份和冬、春、夏、秋，例如 2025冬 > "))
        except argparse.ArgumentTypeError as exc:
            print(exc)
        except EOFError:
            parser.error("请在命令后加上季度，例如 2025-winter")

    sys.path.insert(0, str(ROOT / "scripts"))
    import source_blind as collector

    folder = collector.OUT / period
    print(f"正在整理 {period} 的动画主题曲。首次采集需要联网，可能需要几分钟。", flush=True)
    try:
        report = collector.run(period)
    except (ValueError, OSError, KeyError, IndexError) as exc:
        print(f"未完成采集，请检查网络、目录写入权限和缓存版本。详情：{exc}", file=sys.stderr)
        return 1
    if report["errors"]:
        print("部分来源不可用，清单可能缺项。请查看结果目录中的 blind.json。")
    if not report["songs"]:
        print(f"没有找到可用歌曲，请检查季度和来源状态。结果目录：{folder}")
        return 1
    page = folder / "index.html"
    print(f"已整理 {report['songs']} 首歌，涉及 {report['final']} 条用途，其中 {report['single']} 条只有单一来源。")
    print(f"打开网页  {page}\n歌曲表格  {folder / 'songs.csv'}")
    show = args.open or args.period is None
    if not args.collect_only:
        import asyncio
        from importlib.util import find_spec
        if find_spec("mcp") and find_spec("applemusic_mcp"):
            from music import sync
            year, season = period.split("-")
            label = "冬春夏秋"[SEASONS.index(season)]
            name = args.playlist or f"{year} 年{label}季动画 OP ED"
            return asyncio.run(sync(folder, name, show))
        print("未安装 Apple Music 组件，仅生成清单。按 README 安装依赖并登录即可导入。")
        if args.apple or args.playlist:
            return 1
    if show:
        webbrowser.open(page.as_uri())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("已停止。再次输入相同季度即可复用已有缓存。")
