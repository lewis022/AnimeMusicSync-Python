import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.export.preview import LABELS, load_preview, public_link
from animemusicsync.export.workbook import publish
from animemusicsync.policy import Action
from animemusicsync.storage.rehearsal import simulate


class RehearsalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(self.enterContext(TemporaryDirectory())) / "fake.db"

    def test_cancel(self) -> None:
        self.assertEqual(simulate(self.path, "cancel"), (Action.STOP, 0))
        self.assertEqual(simulate(self.path, "success"), (Action.STOP, 0))

    def test_timeout_then_restart(self) -> None:
        with self.assertRaises(TimeoutError):
            simulate(self.path, "timeout")
        self.assertEqual(simulate(self.path, "success"), (Action.READ_BACK, 1))

    def test_unknown_and_repeat(self) -> None:
        self.assertEqual(simulate(self.path, "unknown"), (Action.WRITE, 1))
        self.assertEqual(simulate(self.path, "unknown"), (Action.READ_BACK, 1))
        self.assertEqual(simulate(self.path, "verified"), (Action.READ_BACK, 1))
        self.assertEqual(simulate(self.path, "success"), (Action.STOP, 1))

    def test_duplicate_and_name_collision(self) -> None:
        self.assertEqual(simulate(self.path, "success"), (Action.WRITE, 1))
        self.assertEqual(simulate(self.path, "success"), (Action.READ_BACK, 1))
        self.assertEqual(
            simulate(self.path.with_name("new.db"), "conflict"), (Action.READ_BACK, 0)
        )


@unittest.skipUnless(Path("reports/py04/summary.json").is_file(), "独立包不含季度数据")
class ExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.path = Path(self.enterContext(TemporaryDirectory())) / "test.xlsx"
        self.data = load_preview(Path("reports"))

    def test_order(self) -> None:
        rows = self.data.tables["歌曲"][1:]
        dates = [r[0].ljust(10, "9") for r in rows]
        self.assertEqual(dates, sorted(dates))
        for a, b in zip(rows, rows[1:], strict=False):
            if a[:2] == b[:2]:
                self.assertLessEqual(LABELS.index(a[2]), LABELS.index(b[2]))
        self.assertEqual(
            len({r[9] for r in rows if r[9]}), self.data.counts["去重录音"]
        )

    def test_public_links_and_diagnostic(self) -> None:
        for url in (
            "file:///private",
            "https://a@b/",
            "https://x.test/?token=private",
            "javascript:alert(1)",
        ):
            self.assertFalse(public_link(url))
        self.data.tables["歌曲"][1][3] = "private"
        path = self.path.with_suffix(".json")
        publish(path, self.data, diagnostic=True)
        doc = json.loads(path.read_bytes())
        self.assertEqual(set(doc), {"stage", "region", "period", "counts"})
        self.assertNotIn("private", path.read_text())
        self.assertTrue(all(type(n) is int for n in doc["counts"].values()))

    def test_broken_report(self) -> None:
        with (
            patch("animemusicsync.export.preview.digest", return_value="different"),
            self.assertRaises(ValueError),
        ):
            load_preview(Path("reports"))

    def test_cancel_timeout(self) -> None:
        self.path.write_bytes(b"old")
        with self.assertRaises(TimeoutError):
            publish(self.path, self.data, timeout=0)
        with patch("animemusicsync.export.workbook.workbook") as build:
            with self.assertRaises(InterruptedError):
                publish(self.path, self.data, cancelled=lambda: build.called)
        self.assertEqual(self.path.read_bytes(), b"old")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_workbook(self) -> None:
        try:
            import xlsxwriter  # noqa: F401
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest("请用 uv run check.py 安装导出测试依赖")
        self.data.tables["歌曲"][1][3] = "=1+1"
        publish(self.path, self.data)
        before = self.path.read_bytes()
        publish(self.path, self.data)
        self.assertEqual(before, self.path.read_bytes())
        book = load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, list(self.data.tables))
        for name, table in self.data.tables.items():
            sheet = book[name]
            self.assertEqual(sheet.max_row, len(table) + 1)
            self.assertFalse(any(c.data_type == "f" for row in sheet for c in row))
        self.assertEqual(book["歌曲"]["D3"].value, "=1+1")
        self.assertEqual(
            sum(bool(c.hyperlink) for c in book["歌曲"]["K"]), self.data.counts["预选"]
        )
