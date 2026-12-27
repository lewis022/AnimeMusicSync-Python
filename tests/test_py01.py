import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from py01 import HERE, INPUTS, MANIFEST, SOURCE, analyze, overlap, replay, verify


class EpisodeTest(unittest.TestCase):
    def test_intersection(self) -> None:
        self.assertEqual(overlap("#89～#101", [90, 101, 102]), [90, 101])
        self.assertEqual(overlap("#13、#15～", [12, 13, 14, 15, 17]), [13, 15, 17])
        self.assertEqual(overlap("#13～", [12]), [])
        self.assertEqual(overlap("#1、特別編", [1]), [1])
        self.assertEqual(overlap("1", [1]), [1])

    def test_unknown_is_not_exclusion(self) -> None:
        for note in ("", "特別編", "#1、特別編", "#13～#1", "?"):
            self.assertIsNone(overlap(note, [2]))
        self.assertIsNone(overlap("#1", []))


@unittest.skipUnless(
    (HERE.parents[1] / "docs/PHASE2.md").exists(), "独立包不含工作区旧档"
)
class FrozenTest(unittest.TestCase):
    def test_replay(self) -> None:
        d = replay(SOURCE)
        self.assertEqual(len(MANIFEST), 11)
        self.assertEqual(
            d["legacy"],
            dict(
                scope=115,
                songs=172,
                final=185,
                single=49,
                holdout=203,
                matched=160,
                artist=146,
            ),
        )
        self.assertEqual((d["raw"], d["linked"]), (726, 482))
        self.assertEqual(
            d["review"],
            {
                "连续半年番": {"有交集": 15, "无交集": 8, "待核": 3},
                "归入 2021-winter": {"有交集": 14, "无交集": 5, "待核": 15},
                "待核续播分集": {"待核": 44},
            },
        )
        self.assertEqual(len(d["runs"]), 3)
        for run in d["runs"]:
            self.assertEqual(run["snapshot_hits"], len(INPUTS))
        report = json.loads(
            (HERE.parent / "reports/py01.json").read_text(encoding="utf-8")
        )
        for key in ("cases", "legacy", "review", "roles", "formats", "exceptions"):
            self.assertEqual(d[key], report[key])

    def test_changed_copy(self) -> None:
        with TemporaryDirectory() as folder:
            copy = Path(folder)
            for name in MANIFEST:
                (copy / name).write_bytes((SOURCE / name).read_bytes())
            verify(copy)
            (copy / "blind.json").write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "blind.json"):
                verify(copy)

    def test_duplicate_reference_even_if_total_unchanged(self) -> None:
        files = {name: (SOURCE / name).read_bytes() for name in INPUTS}
        evidence = json.loads(files["evidence.json"])
        evidence["exceptions"][0]["ref"] = evidence["exceptions"][1]["ref"]
        files["evidence.json"] = json.dumps(evidence).encode()
        with self.assertRaisesRegex(ValueError, "来源遗漏或重复"):
            analyze(files)
