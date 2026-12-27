# /// script
# dependencies = ["mypy==2.5.0", "ruff==0.17.8", "xlsxwriter==3.2.5", "openpyxl==3.1.5"]
# ///
"""Run with uv run check.py. No tool dependencies in the distributed package."""

import os
import subprocess
import sys
import unittest
from pathlib import Path


def offline(event: str, args: tuple[object, ...]) -> None:
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise PermissionError("离线测试禁止联网")


def main() -> None:
    root = Path(__file__).resolve().parent
    os.chdir(root)
    for command in (
        ["ruff", "check", "."],
        ["ruff", "format", "--check", "."],
        ["mypy", "src", "tests", "packaging", "check.py", "brief.py"],
    ):
        subprocess.run(command, check=True)
    sys.addaudithook(offline)
    suite = unittest.defaultTestLoader.discover("tests")
    if (
        not suite.countTestCases()
        or not unittest.TextTestRunner().run(suite).wasSuccessful()
    ):
        raise SystemExit(1)
    index = root.parent / "scripts/file_index.py"
    if index.is_file():
        subprocess.run([sys.executable, str(index), "--check"], check=True)


if __name__ == "__main__":
    main()
