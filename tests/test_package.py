"""Smoke test the independent package without the workspace or an Agent."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class PackageTest(unittest.TestCase):
    def test_import_without_workspace_or_site_packages(self) -> None:
        src = Path(__file__).resolve().parents[1] / "src"
        with tempfile.TemporaryDirectory() as empty:
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-B",
                    "-c",
                    "import sys; sys.path.insert(0, sys.argv[1]); "
                    "from animemusicsync import sources, matching, apple_music, storage, export, cli, policy",
                    str(src),
                ],
                cwd=empty,
                check=True,
            )
