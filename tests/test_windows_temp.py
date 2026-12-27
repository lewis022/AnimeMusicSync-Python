import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.cli.windows_temp import configure_temp


class WindowsTempTests(unittest.TestCase):
    def setUp(self) -> None:
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve() / "新电脑 测试"
        self.root.mkdir()
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(tempfile, "tempdir", None))

    def test_missing_and_blocked(self) -> None:
        bad = self.root / "blocked"
        bad.write_text("untouched")
        os.environ.update(
            TMP=str(bad), TEMP=str(self.root / "missing"), TMPDIR="relative"
        )
        self.assertEqual(configure_temp(self.root), self.root / "AnimeMusicSync/Temp")
        self.assertEqual(tempfile.gettempdir(), os.environ["TMP"])
        self.assertEqual(os.environ["TMP"], os.environ["TEMP"])
        self.assertEqual(bad.read_text(), "untouched")
        self.assertFalse((self.root / "missing").exists())

    def test_existing(self) -> None:
        os.environ.update(TMP=str(self.root), TEMP=str(self.root))
        before = dict(os.environ)
        configure_temp(self.root)
        self.assertEqual(dict(os.environ), before)
        self.assertFalse(list(self.root.iterdir()))

    def test_one_good(self) -> None:
        os.environ.update(TMP=str(self.root), TEMP="missing")
        self.assertEqual(configure_temp(self.root), self.root)
        self.assertEqual(os.environ["TEMP"], str(self.root))

    def test_no_directory(self) -> None:
        with self.assertRaises(OSError):
            configure_temp(Path("."))
