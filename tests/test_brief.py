import unittest

from brief import DOCUMENT, brief


class BriefTest(unittest.TestCase):
    def test_missing_or_duplicate(self) -> None:
        for text in ("", "| PY01 | a\n| PY01 | b"):
            with self.assertRaises(ValueError):
                brief(text, "PY01")

    def test_section_boundary(self) -> None:
        text = "## A\nfirst\n### B\nsecond\n| PY01 | a\n| PY02 | b"
        self.assertEqual(brief(text, "PY01", "A"), "| PY01 | a\n## A\nfirst")

    @unittest.skipUnless(DOCUMENT.is_file(), "独立包不含工作区需求文档")
    def test_all_steps(self) -> None:
        text = DOCUMENT.read_text(encoding="utf-8")
        for n in range(1, 9):
            self.assertEqual(len(brief(text, f"PY{n:02}").splitlines()), 1)
        self.assertIn("首测", brief(text, "PY01", "选曲规则"))
