import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.cli.evaluate import freeze
from animemusicsync.matching.audit import (
    alias_agreement,
    category,
    ratio,
    reference,
    score,
)
from animemusicsync.sources.compare import work_heading
from animemusicsync.sources.season import Row

CASE: Row = dict(
    work="作品 第4シリーズ",
    role="OP",
    title="光",
    artist="甲",
    group="常规",
    rank="a",
    sources=["https://a.example", "https://b.example"],
)
SONG: Row = dict(
    name="光",
    artistName="甲",
    playable=True,
    releaseDate="2020-06-01",
    albumName="光",
    isrc="JPABC2012345",
    durationInMillis=240000,
    url="https://music.apple.com/cn/album/a/1?i=2",
)


class AuditTests(unittest.TestCase):
    def test_freeze(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "first.json"
            freeze(path, [1])
            freeze(path, [1])
            with self.assertRaises(ValueError):
                freeze(path, [2])

    def test_roles(self) -> None:
        self.assertEqual(category(CASE, ["#1～#12"]), "常规")
        self.assertEqual(category(CASE, ["#12"]), "特殊")
        self.assertEqual(category(dict(CASE, role="IN"), ["#12"]), "插曲")

    def test_legacy_heading(self) -> None:
        self.assertEqual(work_heading("作品 | OP・ED"), "作品")
        self.assertEqual(work_heading("作品 | EDEN"), "作品 | EDEN")

    def test_alias_requires_same_credit_and_unique_work(self) -> None:
        row = dict(CASE, line=1, blocked="对照差异")
        signed: Row = dict(review_signed=[0])
        other: Row = dict(
            input=dict(CASE, work="作品 第4期"),
            review_signed=[],
            review_indices=[],
            other_title_indices=[0],
        )
        self.assertTrue(alias_agreement(row, [signed, other]))
        self.assertFalse(alias_agreement(row, [other]))
        self.assertFalse(
            alias_agreement(row, [signed, dict(other, other_title_indices=[0, 2])])
        )
        for key, value in (("artist", "乙"), ("role", "ED"), ("work", "作品 第3期")):
            self.assertFalse(
                alias_agreement(
                    row, [signed, dict(other, input={**other["input"], key: value})]
                )
            )

    def test_inconclusive(self) -> None:
        self.assertIsNone(ratio(0, 0)["rate"])
        for hits in (
            [],
            [dict(SONG, artistName="乙")],
            [dict(SONG, playable=False)],
            [SONG, dict(SONG, isrc="JPABC2012346")],
            [dict(SONG, albumName="Live")],
        ):
            self.assertFalse(reference(CASE, hits)[0])

    def test_missing_candidate_still_in_denominator(self) -> None:
        draft: Row = dict(
            period="2020-summer",
            works={
                "a": dict(
                    name=CASE["work"],
                    origin="JP",
                    format="TV",
                    start=dict(year=2020, month=7),
                )
            },
            candidates=[],
        )
        results = {"光 甲": [SONG]}
        a = score([CASE], draft, [], [], results, {})
        self.assertEqual(a["recall"]["常规"]["rate"], 0)
        self.assertIsNone(a["precision"]["rate"])
        wrong = dict(CASE, song=dict(SONG, isrc="JPABC2012346"))
        b = score([CASE], draft, [wrong], [wrong], results, {})
        self.assertEqual(b["precision"]["rate"], 0)
        self.assertEqual(b["recall"]["常规"]["rate"], 0)
        c = score([CASE], draft, [dict(CASE, song=SONG)], [SONG], {}, {})
        self.assertIsNone(c["precision"]["rate"])
        self.assertEqual(c["precision"]["unresolved"], 1)

    def test_season_suffix_requires_matching_number(self) -> None:
        from animemusicsync.matching.audit import season_name

        self.assertEqual(season_name("作品 弐ノ章 (第2期)"), season_name("作品 弐ノ章"))
        self.assertNotEqual(
            season_name("作品 弐ノ章 (第3期)"), season_name("作品 弐ノ章")
        )

    def test_pool_uses_denominators(self) -> None:
        from animemusicsync.cli.assessment import pool

        def row(ok: int, n: int) -> Row:
            return dict(
                precision=dict(hit=ok, denominator=n, selected=n + 1),
                recall={
                    g: dict(hit=ok, denominator=n, sample=n + 1)
                    for g in ("常规", "特殊", "插曲")
                },
            )

        data = pool([row(1, 1), row(1, 9)])
        self.assertEqual(data["precision"]["rate"], 0.2)
        self.assertEqual(data["recall"]["插曲"]["unresolved"], 2)
        with self.assertRaises(ValueError):
            pool([row(2, 1)])

    def test_reading_and_generic_role_do_not_bypass_other_conflicts(self) -> None:
        use = dict(
            CASE, line=1, blocked="对照差异", artist="eill", references=["a", "b"]
        )
        signed: Row = dict(review_signed=[0])
        reading: Row = dict(
            input=dict(use, artist="eill(エイル)"),
            review_signed=[],
            review_indices=[0],
            other_title_indices=[],
        )
        theme: Row = dict(
            input=dict(use, role="THEME"),
            review_signed=[],
            review_indices=[],
            other_title_indices=[0],
        )
        self.assertTrue(alias_agreement(use, [signed, reading, theme]))
        self.assertFalse(
            alias_agreement(dict(use, references=["a"]), [signed, reading])
        )
        self.assertFalse(
            alias_agreement(
                use, [signed, reading, dict(theme, input=dict(use, role="ED"))]
            )
        )
        self.assertFalse(
            alias_agreement(
                use, [signed, dict(reading, input=dict(use, artist="eill(甲、乙)"))]
            )
        )
