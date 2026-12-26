"""Collect anime opening and ending themes using only the Python standard library."""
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
    args = parser.parse_args()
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
    if args.open or args.period is None:
        webbrowser.open(page.as_uri())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("已停止。再次输入相同季度即可复用已有缓存。")
