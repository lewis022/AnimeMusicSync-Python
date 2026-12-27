# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["pyinstaller==6.22.3", "keyring==25.7.0", "applemusic-mcp[browser]==0.23.0", "playwright==1.66.1", "xlsxwriter==3.2.5"]
# ///
"""Build local desktop preview outside the source tree."""

import runpy
import subprocess
import sys
from pathlib import Path

app = Path(__file__).resolve().parents[1]
backend = {"darwin": "macOS", "win32": "Windows"}[sys.platform]
out = (
    app
    / ".cache"
    / (
        "py08"
        if "--release" in sys.argv
        else "py07"
        if "--py07" in sys.argv
        else "py05"
    )
)
out.mkdir(parents=True, exist_ok=True)
notice = out / "THIRD_PARTY_NOTICES.txt"
runpy.run_path(str(app / "packaging/notices.py"))["collect"](notice)
assets = [notice, app / "LICENSE"]
more = []
for file in assets:
    more.extend(["--add-data", str(file) + ":licenses"])
more.extend(
    ["--add-data", str(app / "tests/fixtures/verified-credits.json") + ":rules"]
)
for suffix in ("", "-review", "-catalog"):
    more.extend(
        [
            "--add-data",
            str(app / "tests/fixtures" / f"2021-spring{suffix}.json") + ":rules",
        ]
    )
if sys.platform == "win32":
    more.extend(["--hidden-import", "win32ctypes.pywin32.win32cred"])
if sys.platform == "darwin":
    more.extend(["--osx-bundle-identifier", "io.github.lewis022.AnimeMusicSync"])
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--windowed",
        "--onefile" if sys.platform == "win32" else "--onedir",
        "--name",
        "AnimeMusicSync",
        *more,
        "--paths",
        str(app / "src"),
        "--hidden-import",
        "keyring.backends." + backend,
        "--add-data",
        str(app / "packaging/applemusic-mcp.LICENSE") + ":licenses",
        "--add-data",
        str(app / "packaging/xlsxwriter.LICENSE") + ":licenses",
        "--copy-metadata",
        "applemusic-mcp",
        "--copy-metadata",
        "mcp",
        "--distpath",
        str(out / "dist"),
        "--workpath",
        str(out / "work"),
        "--specpath",
        str(out),
        str(app / "src/animemusicsync/cli/desktop.py"),
    ],
    cwd=out,
    check=True,
)
