import json
import sys
import unittest
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.cli.catalog import supplement
from animemusicsync.cli.strengthen import OUT, by_line, distinct, summary, trial_tracks
from animemusicsync.matching.crosscheck import (
    Catalog,
    Credits,
    compilation_trials,
    credit_equal,
    usage_basis,
)
from animemusicsync.sources.season import Row

SONG: Row = dict(
    id="101",
    name="青",
    artistName="群星乐队",
    albumName="海边之城第二季 群星乐队 Best",
    durationInMillis=234000,
    isrc="JPAAA2101234",
    releaseDate="2021-04-01",
    playable=True,
    url="https://music.apple.com/cn/album/ab/1?i=101",
)
CREDIT: Row = dict(
    work="海边之城第二季",
    title="青",
    artist="Stars",
    role="ED",
    line=1,
    term="青 Stars",
    wid="a1",
    blocked="",
    album_evidence=[],
)
ARTIST: Row = dict(name="群星乐队", id="22")
LINK: Row = dict(name="群星乐队", artist_id="22", id="101")


class EvidenceTests(unittest.TestCase):
    def test_alias_needs_link(self) -> None:
        db = {"q": [SONG], "artist:Stars": [ARTIST]}

        def check() -> str:
            return str(Catalog(db).check(CREDIT, ["q"])["isrc"])

        self.assertFalse(check())
        db["songs:101"] = [dict(LINK, artist_id="23")]
        self.assertFalse(check())
        db["songs:101"] = [LINK]
        self.assertEqual(check(), SONG["isrc"])
        db["artist:Stars"].append(dict(ARTIST, id="24"))
        self.assertFalse(check())
        db["artist:Stars"] = [ARTIST]
        db["songs:101,102"] = [dict(LINK, artist_id="24")]
        self.assertFalse(check())

    def test_character_list(self) -> None:
        self.assertTrue(credit_equal("甲(乙)、丙(丁)", "甲(CV:乙) & 丙(CV:丁)"))
        self.assertFalse(credit_equal("甲(乙)、丙(丁)", "甲(CV:乙)"))
        self.assertFalse(credit_equal("甲(乙)", "甲(丙)"))
        self.assertFalse(credit_equal("A B", "AB"))

    def test_catalog_conflicts(self) -> None:
        s = dict(SONG, artistName="Stars")
        for alt in (
            dict(s, isrc="JPAAA2101235"),
            dict(s, durationInMillis=280000),
            dict(s, url="https://music.apple.com/us/album/ab/1?i=101"),
            dict(s, playable=False),
            dict(s, albumName="Remastered"),
        ):
            self.assertFalse(Catalog({"q": [s, alt]}).check(CREDIT, ["q"])["isrc"])
        self.assertFalse(
            Catalog({"q": [dict(s, albumName="Live")]}).check(CREDIT, ["q"])["isrc"]
        )
        self.assertEqual(
            Catalog({"q": [dict(s, albumName="Live"), s]}).check(CREDIT, ["q"])["isrc"],
            s["isrc"],
        )

    def test_source_independence_and_dates(self) -> None:
        c: Row = dict(
            CREDIT,
            episodes=[3],
            rows=[
                dict(
                    url="https://source.jp/1", source="calendar", ref="123:1", note="#3"
                )
            ],
        )
        w: Row = dict(origin="JP", tid="123", aired={"3": "2021-04-02"})

        def result(other: str) -> str:
            return str(usage_basis(c, w, "2021-spring", [other])["reason"])

        self.assertTrue(result("https://source.jp/2"))
        self.assertFalse(result("https://second.jp/1"))
        w["aired"]["3"] = "2021-07-02"
        self.assertTrue(result("https://second.jp/1"))
        w["tid"] = "124"
        self.assertIn("编号", result("https://second.jp/1"))

    def test_alias_not_substitute(self) -> None:
        c = Credits(dict(candidates=[], aliases={"甲2期": "甲2シリーズ"}), [])
        source = dict(CREDIT, work="甲 第2期")
        self.assertTrue(c.same(source, dict(source, work="甲 第2シリーズ")))
        self.assertFalse(c.same(source, dict(source, work="甲 第3シリーズ")))
        self.assertFalse(c.same(source, dict(source, role="OP")))

    def test_compilation_requires_distinct_songs(self) -> None:
        s: Row = dict(
            SONG, albumName=CREDIT["work"] + " Stars Best", artistName="Stars"
        )
        second: Row = dict(
            s, id="102", name="赤", url=s["url"][:-1] + "2", isrc="JPAAA2102222"
        )
        album: Row = dict(
            id="1", artist="Stars", name=s["albumName"], single=False, compilation=True
        )
        cn = Catalog({"albums:1": [album], "青 Stars": [s], "赤 Stars": [second]})
        other: Row = dict(CREDIT, title="赤", term="赤 Stars", line=2)
        self.assertFalse(compilation_trials([CREDIT, CREDIT], cn))
        self.assertEqual(len(compilation_trials([CREDIT, other], cn)), 2)
        self.assertFalse(compilation_trials([CREDIT, dict(other, blocked="冲突")], cn))
        self.assertFalse(compilation_trials([CREDIT, dict(other, wid="b")], cn))
        # The desktop must independently corroborate each use, even on the same album.
        uses = [CREDIT, other, dict(other, line=3, role="IN")]
        self.assertFalse(supplement(uses, cn.cache, set(), {1})[1])
        rows, tracks = supplement(uses, cn.cache, set(), {1, 2})
        self.assertEqual([t["lines"] for t in tracks], [[1], [2]])
        self.assertNotIn("song", rows[2])
        self.assertEqual(
            rows[0]["album_evidence"][0]["support"], sorted([s["isrc"], second["isrc"]])
        )
        rows, tracks = supplement(uses, cn.cache, set(), {1, 2, 3})
        self.assertEqual([t["lines"] for t in tracks], [[1], [2, 3]])
        self.assertEqual(CREDIT["album_evidence"], [])
        conflict = dict(s, isrc="JPAAA2104444")
        self.assertFalse(
            supplement(uses, {**cn.cache, "青 Stars": [s, conflict]}, set(), {1, 2, 3})[
                1
            ]
        )
        self.assertFalse(
            supplement(
                uses,
                {**cn.cache, "albums:1,2": [dict(album, name="Live")]},
                set(),
                {1, 2, 3},
            )[1]
        )
        # An already chosen single beats the same recording on the compilation.
        single = dict(
            s,
            id="103",
            albumName="青 - Single",
            url="https://music.apple.com/cn/album/ab/2?i=103",
        )
        extra = {
            "albums:1,2": [
                album,
                dict(
                    album,
                    id="2",
                    compilation=False,
                    single=True,
                    name=single["albumName"],
                ),
            ],
            "青 Stars": [s, single],
        }
        _, tracks = supplement(uses, {**cn.cache, **extra}, set(), {1, 2, 3})
        self.assertEqual(tracks[0]["song"], single)
        second["isrc"] = s["isrc"]
        self.assertFalse(compilation_trials([CREDIT, other], cn))

    def test_trial_keeps_uses(self) -> None:
        checks = {i: dict(usage=dict(method="分集")) for i in [1, 2]}
        additions = [dict(song=SONG, line=i, support={}) for i in [1, 2]]
        tracks = trial_tracks(additions, checks, [])
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["lines"], [1, 2])
        self.assertEqual(trial_tracks(additions, checks, tracks), [])
        with self.assertRaises(ValueError):
            by_line(tracks + tracks)

    def test_alias_duplicate(self) -> None:
        c: Row = dict(
            period="2020-winter",
            line=4,
            expected="a",
            group="常规",
            original=[],
            selected=[],
        )
        self.assertEqual(distinct([c, c]), [c])
        self.assertEqual(len(distinct([c, dict(c, period="2021-winter")])), 2)
        with self.assertRaises(ValueError):
            distinct([c, dict(c, expected="b")])

    @unittest.skipUnless((OUT / "summary.json").exists(), "独立包不含本机缓存")
    def test_frozen_outputs(self) -> None:
        records = json.loads((OUT / "recordings.json").read_bytes())
        cases = json.loads((OUT / "cases.json").read_bytes())
        data = json.loads((OUT / "summary.json").read_bytes())
        self.assertEqual(
            (len(cases), data["recordings"], data["previous_known"]), (362, 112, 41)
        )
        self.assertEqual(len(set((r["period"], r["rank"]) for r in cases)), len(cases))
        self.assertEqual(
            len(set((t["period"], t["code"]) for t in records)), len(records)
        )
        self.assertEqual(
            summary(cases, records), {k: data[k] for k in summary(cases, records)}
        )
        self.assertEqual(
            Counter(c["group"] for c in cases), {"常规": 205, "特殊": 56, "插曲": 101}
        )

    @unittest.skipUnless((OUT / "PY06.xlsx").exists(), "独立包不含六季数据")
    def test_workbook_agrees_with_data(self) -> None:
        try:
            from openpyxl import load_workbook
        except ImportError:
            self.skipTest("uv run check.py 包含工作簿回读依赖")
        book = load_workbook(OUT / "PY06.xlsx")
        self.addCleanup(book.close)
        self.assertEqual(
            book.sheetnames, ["概览", "待补录音", "录音核查", "用途对照", "核查来源"]
        )
        cases = json.loads((OUT / "cases.json").read_bytes())
        records = json.loads((OUT / "recordings.json").read_bytes())
        self.assertEqual(book["用途对照"].max_row, len(cases) + 2)
        self.assertEqual(book["录音核查"].max_row, len(records) + 2)
        missed = {
            c["expected"]
            for c in cases
            if c["expected"] and c["expected"] not in c["selected"]
        }
        self.assertEqual(
            missed, {r[4].value for r in book["待补录音"].iter_rows(min_row=3)}
        )
        for row, record in zip(
            book["录音核查"].iter_rows(min_row=3), records, strict=True
        ):
            self.assertEqual(row[7].value, record["code"])
            self.assertEqual(row[9].hyperlink.target, record["song"]["url"])
        for sheet in book:
            self.assertFalse(any(c.data_type == "f" for row in sheet for c in row))
