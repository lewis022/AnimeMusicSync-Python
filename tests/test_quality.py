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

    def test_cast_evidence(self) -> None:
        from animemusicsync.matching.audit import aligned_sources

        u: Row = dict(
            work="作品",
            artist="甲(乙)、丙(丁)",
            role="ED",
            title="歌",
            line=1,
            blocked="对照差异",
            references=["https://cal.syoboi.jp/a", "https://oto-atlas.com/a"],
        )

        def credit(a: str) -> Row:
            return dict(
                input=dict(u, artist=a),
                review_signed=[],
                review_indices=[0],
                other_title_indices=[],
            )

        full = credit("甲（CV.乙）＆丙（CV.丁）")
        short = credit("甲＆丙")
        self.assertTrue(aligned_sources(u, [full, short]))
        self.assertFalse(aligned_sources(u, [short]))
        self.assertFalse(
            aligned_sources(dict(u, references=u["references"][:1]), [full])
        )
        for name in ("甲(戊)、丙(丁)", "甲", "丙＆甲"):
            self.assertFalse(aligned_sources(u, [full, credit(name)]))

    def test_language(self) -> None:
        from animemusicsync.matching.language import annotated, reading
        from animemusicsync.matching.recordings import version

        self.assertEqual(reading("つなぎあい"), "tsunagiai")
        self.assertFalse(reading("絆"))
        u: Row = dict(
            title="ヒトヒラ",
            artist="A",
            language_period="2024-spring",
            term="a",
            wid="w",
            role="OP",
            line=1,
            blocked="",
        )
        hit: Row = dict(name="Hitohira", releaseDate="2024-04-01", artistName="A")
        self.assertTrue(version(u, hit))
        for bad in [
            dict(hit, name="Hitohira Remix"),
            dict(hit, releaseDate="2021-01-01"),
        ]:
            self.assertIsNone(version(u, bad))
        a = dict(u, title="Start")
        b = dict(u, title="End", artist="B", term="b", role="ED", line=2)
        x = dict(hit, name="Start (from Title)")
        y = dict(hit, name="End (from Title)", artistName="B")
        self.assertIsNone(version(a, x))
        self.assertTrue(version(annotated([a, b], {"a": [x], "b": [y]})[0], x))
        for bad in [dict(b, wid="z"), dict(b, blocked="conflict"), dict(b, role="OP")]:
            self.assertIsNone(version(annotated([a, bad], {"a": [x], "b": [y]})[0], x))

    def test_secondary(self) -> None:
        from animemusicsync.sources.draft import additional_roles, secondary

        c: Row = dict(
            wid="w",
            title="歌",
            role="OP",
            artist="甲",
            episodes=[],
            rows=[dict(source="calendar", ref="1:0")],
        )
        head = "*オープニングテーマ「歌」\n:歌:甲\n"
        body = (
            head
            + "-#1、#2はオープニングテーマなし、オープニング映像を#2のエンディングとして使用\n-#3は挿入歌としても使用"
        )
        self.assertEqual(secondary(body, c), {"ED": {2}, "IN": {3}})
        self.assertFalse(secondary(head + "-#1はオープニング映像を本編終了後に放送", c))
        self.assertFalse(secondary(body.replace(":歌:甲", ":歌(#1):甲\n:歌(#2):乙"), c))
        data: Row = dict(titles=[dict(TID="1", Comment=body)])
        review: Row = dict(
            candidates=[c],
            works={"w": dict(tid="1", origin="JP", aired={"2": "2024-04-01"})},
        )
        additional_roles(data, review)
        self.assertEqual([x["role"] for x in review["candidates"]], ["OP", "ED"])
        self.assertEqual(review["candidates"][1]["episodes"], [2])
