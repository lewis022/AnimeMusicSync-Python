import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.matching.audit import corroborated_variant
from animemusicsync.sources.season import Row


class Quality(unittest.TestCase):
    def test_cour(self) -> None:
        u: Row = dict(
            work="作品", role="OP", artist="甲", title="歌", line=1, blocked="对照差异"
        )
        anchor = dict(input=u, review_signed=[0])
        other: Row = dict(
            input=dict(u, work="作品 第1クール"),
            review_signed=[],
            review_indices=[],
            other_title_indices=[0],
        )
        self.assertTrue(corroborated_variant(u, [anchor, other]))
        self.assertFalse(corroborated_variant(u, [other]))
        for change in [
            dict(work="作品 第2クール"),
            dict(artist="乙"),
            dict(role="ED"),
            dict(title="歌!"),
        ]:
            self.assertFalse(
                corroborated_variant(
                    u, [anchor, other, dict(other, input={**other["input"], **change})]
                )
            )
        self.assertFalse(
            corroborated_variant(u, [anchor, dict(other, other_title_indices=[0, 1])])
        )

    def test_localized_pair(self) -> None:
        from animemusicsync.matching.recordings import credit_hits, signed_by, version

        u: Row = dict(
            title="雨",
            artist="甲",
            localized=dict(title="Rain", artist="A"),
            credit_source="https://label.example/",
        )
        hit = dict(name="Rain", artistName="A", id="7")
        self.assertTrue(signed_by(u, hit))
        self.assertTrue(version(u, hit))
        for bad in (dict(hit, name="Rain (live)"), dict(hit, artistName="B")):
            self.assertIsNone(version(u, bad))
        self.assertIsNone(version(dict(u, credit_source=""), hit))
        self.assertEqual(
            credit_hits(u, [dict(hit, name="Rain (instrumental)"), hit]), [hit]
        )
        self.assertFalse(credit_hits(u, [dict(hit, artistName="B"), hit]))
        self.assertTrue(version(dict(title="花 feat. 乙"), dict(name="花 (feat. 乙)")))
        self.assertIsNone(
            version(dict(title="花 feat. 乙"), dict(name="花 (feat. 丙)"))
        )

    def test_short_single(self) -> None:
        from animemusicsync.matching.recordings import choose

        u: Row = dict(title="短歌", artist="歌手")

        def make(i: str, name: str) -> Row:
            return dict(
                id=i,
                name=u["title"],
                artistName=u["artist"],
                isrc="JPAAA2300001",
                albumName=name,
                url=f"https://music.apple.com/cn/album/a/{i}?i={i}",
                playable=True,
                durationInMillis=108000,
            )

        a, b = make("1", "短歌 - Single"), make("2", "专辑")
        albums = {
            s["id"]: dict(
                name=s["albumName"], single=s == a, compilation=False, artist="歌手"
            )
            for s in [a, b]
        }
        self.assertEqual(choose(u, [a, b], albums)["version"], "FULL")
        for group in [
            [a],
            [b],
            [a, dict(b, isrc="JPAAA2300002")],
            [a, dict(b, durationInMillis=110000)],
            [a, dict(b, playable=False)],
            [dict(a, durationInMillis=90000), dict(b, durationInMillis=90000)],
        ]:
            self.assertNotIn("song", choose(u, group, albums))
        self.assertNotIn(
            "song",
            choose(u, [a, b], {**albums, "2": dict(albums["2"], compilation=True)}),
        )

    def test_unknown_not_evidence(self) -> None:
        from animemusicsync.sources.compare import compare, ranking

        body = '<h2><a href="/ja/anime/123/">番</a></h2><p class="mt0 dib">{}</p><p>「題」</p><p>人</p>'
        entries = ranking(body.format(""))
        self.assertEqual(entries[0]["role"], "UNKNOWN")
        draft = dict(aliases={}, candidates=[dict(entries[0], role="OP")])
        self.assertFalse(compare(draft, entries)[0]["signed"])
        with self.assertRaises(ValueError):
            ranking(body.format("unknown format"))
