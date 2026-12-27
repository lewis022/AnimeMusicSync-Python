import io
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.catalog import run
from animemusicsync.matching.catalog import cache, collect, inputs, parse, saved, search
from animemusicsync.matching.recordings import choose, enrich, resolve
from animemusicsync.sources.season import Row

USE: Row = dict(
    title="虹", artist="甲", term="虹 甲", blocked="", line=1, wid="w1", role="OP"
)
SONG: Row = dict(
    id="1",
    name="虹",
    artistName="甲",
    albumName="虹 - Single",
    isrc="JPABC2100001",
    durationInMillis=210000,
    playable=True,
    url="https://music.apple.com/cn/album/test/11?i=1",
)
ALBUM: Row = dict(id="11", name="虹 - Single", artist="甲", single=True)
DETAILS = {"11": ALBUM}


class RecordingTests(unittest.TestCase):
    def test_wrong_credit_and_versions(self) -> None:
        changes: list[Row] = [
            dict(artistName="乙"),
            dict(isrc=None),
            dict(durationInMillis=90000),
            dict(playable=False),
            dict(url=SONG["url"].replace("/cn/", "/jp/")),
            dict(albumName="Live"),
            *[
                dict(name="虹 " + x)
                for x in (
                    "Live",
                    "Cover",
                    "Instrumental",
                    "English Version",
                    "Remix",
                    "Remastered",
                    "再録",
                )
            ],
        ]
        for change in changes:
            self.assertNotIn("song", choose(USE, [{**SONG, **change}], DETAILS))
        self.assertEqual(choose(USE, [], DETAILS)["status"], "未匹配")

    def test_unreleased_needs_explicit_evidence(self) -> None:
        rows, _ = resolve(
            [USE, dict(USE, unreleased_evidence="发行方公告")], {"虹 甲": []}, set()
        )
        self.assertEqual([r["status"] for r in rows], ["未匹配", "未发行"])

    def test_character_credit(self) -> None:
        c = dict(USE, artist="甲(乙)、丙(丁)")
        s = dict(SONG, artistName="甲(CV:乙) & 丙(CV:丁)")
        details = {"11": dict(ALBUM, artist=s["artistName"])}
        self.assertIn("song", choose(c, [s], details))
        self.assertNotIn("song", choose(c, [dict(s, artistName="甲(CV:乙)")], details))

    def test_recording_conflict(self) -> None:
        for other in (
            dict(SONG, isrc="JPABC2100002"),
            dict(SONG, durationInMillis=240000),
        ):
            self.assertNotIn("song", choose(USE, [SONG, other], DETAILS))

    def test_tv_fallback(self) -> None:
        tv = dict(
            SONG,
            id="2",
            name="虹 (TV Size Ver.)",
            url=SONG["url"][:-1] + "2",
            durationInMillis=90000,
            isrc="JPABC2100002",
        )
        self.assertEqual(choose(USE, [tv], DETAILS)["version"], "TV_SIZE")
        self.assertEqual(choose(USE, [tv, SONG], DETAILS)["song"], SONG)
        self.assertNotIn("song", choose(USE, [tv, dict(SONG, isrc=None)], DETAILS))
        self.assertNotIn("song", choose(USE, [tv] * 25, DETAILS))

    def test_priority_and_compilations(self) -> None:
        alt = dict(
            SONG,
            id="2",
            albumName="光",
            url="https://music.apple.com/cn/album/test/12?i=2",
        )
        album = dict(ALBUM, id="12", single=False, name="光")
        self.assertEqual(
            choose(USE, [SONG, alt], dict(DETAILS, **{"12": album}))["song"], alt
        )
        self.assertEqual(
            choose(
                USE,
                [SONG, alt],
                {"11": dict(ALBUM, cover_evidence="source"), "12": album},
            )["song"],
            SONG,
        )
        compilation = dict(album, compilation=True)
        self.assertNotIn("song", choose(USE, [alt], {"12": compilation}))
        self.assertIn(
            "song",
            choose(
                USE, [alt], {"12": dict(compilation, compilation_evidence="source")}
            ),
        )

    def test_artist_link_requires_same_id_and_name(self) -> None:
        hit = dict(SONG, artistName="A")
        results = {
            "虹 甲": [hit],
            "artist:甲": [dict(id="7", name="A")],
            "songs:1": [dict(id="1", name="A", artist_id="7")],
        }
        self.assertIn("artist_match", enrich([USE], results)[0])
        for change in (dict(artist_id="8"), dict(name="B")):
            altered = {**results, "songs:1": [{**results["songs:1"][0], **change}]}
            self.assertNotIn("artist_match", enrich([USE], altered)[0])

    def test_dedupe_keeps_usages(self) -> None:
        results = {"虹 甲": [SONG], "albums:11": [ALBUM]}
        rows, tracks = resolve(
            [USE, dict(USE, line=2), dict(USE, line=3, blocked="对照差异")],
            results,
            set(),
        )
        self.assertEqual([x["lines"] for x in tracks], [[1, 2]])
        self.assertEqual(rows[-1]["status"], "隔离")


class QueueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.path = (
            Path(self.enterContext(tempfile.TemporaryDirectory())) / "cache.sqlite"
        )
        self.db = cache(self.path)
        self.addCleanup(self.db.close)

    def test_429_and_resume(self) -> None:
        fetch = Mock(side_effect=[[], Stop("限流 429")])
        with self.assertRaises(Stop):
            collect(self.db, ["a", "b", "c"], fetch, 0)
        self.assertEqual(fetch.call_count, 2)
        self.db.close()
        db = cache(self.path)
        self.addCleanup(db.close)
        self.assertEqual(saved(db), {"a": []})
        uses = [dict(USE, term=t) for t in ("a", "b", "c")]
        with (
            patch("animemusicsync.cli.catalog.isolate_desktop"),
            patch(
                "animemusicsync.cli.catalog.cn_headers", return_value={"dummy": "dummy"}
            ),
            patch("animemusicsync.cli.catalog.search", return_value=[]) as mocked,
            patch("animemusicsync.matching.catalog.time.sleep"),
        ):
            summary, _, _ = run(db, uses, True, None)
            self.assertEqual([c.args[0] for c in mocked.call_args_list], ["b", "c"])
            self.assertFalse(summary["pending"])
            self.assertEqual(run(db, uses, False, None), run(db, uses, True, None))
            self.assertEqual(mocked.call_count, 2)

    def test_stage_resume(self) -> None:
        with (
            patch("animemusicsync.cli.catalog.isolate_desktop"),
            patch(
                "animemusicsync.cli.catalog.cn_headers", return_value={"dummy": "dummy"}
            ),
            patch("animemusicsync.cli.catalog.search", return_value=[SONG]) as lookup,
            patch(
                "animemusicsync.matching.catalog.albums", return_value=[ALBUM]
            ) as info,
            patch("animemusicsync.matching.catalog.time.sleep"),
        ):
            summary, _, tracks = run(self.db, [USE], True, 1)
            self.assertEqual(summary["pending"], ["albums:11"])
            self.assertFalse(tracks)
            summary, _, tracks = run(self.db, [USE], True, 1)
            self.assertEqual(tracks[0]["lines"], [1])
            self.assertFalse(summary["pending"])
            info.assert_called_once()
            lookup.assert_called_once()

    def test_album_cache_repartition(self) -> None:
        from animemusicsync.matching.catalog import fill_albums

        collect(self.db, ["albums:11"], lambda _: [ALBUM], 0)
        with (
            patch(
                "animemusicsync.matching.catalog.albums",
                return_value=[dict(ALBUM, id="22")],
            ) as lookup,
            patch("animemusicsync.matching.catalog.time.sleep"),
        ):
            fill_albums(self.db, ["albums:11,22"], {})
            lookup.assert_called_once_with("albums:22", {})
            fill_albums(self.db, ["albums:22,11"], {})
            lookup.assert_called_once()
        self.assertEqual(
            [a["id"] for a in saved(self.db)["albums:22,11"]], ["22", "11"]
        )

    def test_errors_and_retry(self) -> None:
        fetch = Mock(side_effect=[OSError, OSError, []])
        collect(self.db, ["a", "b"], fetch, 0)
        self.assertEqual(saved(self.db), {"b": []})
        self.assertEqual(fetch.call_count, 3)

    def test_cn_only_no_account_header(self) -> None:
        with patch("animemusicsync.matching.catalog.build_opener") as opener:
            call = opener.return_value.open
            call.return_value = io.BytesIO(b'{"results":{}}')
            self.assertEqual(
                search(
                    "x&country=jp",
                    {"Music-User-Token": "private", "Authorization": "dummy"},
                ),
                [],
            )
            req = call.call_args.args[0]
            self.assertTrue(
                req.full_url.startswith(
                    "https://api.music.apple.com/v1/catalog/cn/search?"
                )
            )
            self.assertNotIn("&country=", req.full_url)
            self.assertNotIn("private", req.headers.values())
            call.side_effect = HTTPError("url", 429, "", Message(), None)
            with self.assertRaisesRegex(Stop, "429"):
                search("x", {})

    def test_metadata_only(self) -> None:
        item = dict(
            id="2",
            type="songs",
            attributes=dict(
                name="a", artistName="b", previews=["skip"], artwork="skip"
            ),
        )
        self.assertNotIn(
            "skip", str(parse(dict(results=dict(songs=dict(data=[item])))))
        )
        with self.assertRaises(ValueError):
            parse(dict(results=[], errors=[]))

    def test_source_conflicts(self) -> None:
        root = Path("reports/py03")
        if not (root / "review.json").exists():
            self.skipTest("独立包未含来源")
        uses = inputs(root)
        self.assertEqual(sum(c["blocked"] == "来源作品编号不符" for c in uses), 7)
        self.assertEqual(sum(c["blocked"] == "对照差异" for c in uses), 34)
        self.assertEqual(len({c["term"] for c in uses if not c["blocked"]}), 219)


class PreviewTests(unittest.TestCase):
    def test_preview_consistency(self) -> None:
        import json

        report = Path("reports/py04")
        if not (report / "summary.json").is_file():
            self.skipTest("独立包不含本机样本")
        summary = json.loads((report / "summary.json").read_bytes())
        tracks = json.loads((report / "tracks.json").read_bytes())
        rows = json.loads((report / "usages.json").read_bytes())
        self.assertEqual(sum(summary["usages"].values()), len(rows))
        self.assertEqual(len(tracks), summary["recordings"])
        self.assertEqual(len(tracks), len({t["song"]["isrc"] for t in tracks}))
        self.assertEqual(len(tracks), len({t["song"]["id"] for t in tracks}))
        self.assertEqual(
            sorted(i for t in tracks for i in t["lines"]),
            [r["line"] for r in rows if r["status"] == "预选"],
        )
        for t in tracks:
            self.assertTrue(
                t["song"]["url"].startswith("https://music.apple.com/cn/album/")
            )
            self.assertTrue(t["song"]["playable"])
            for i in t["lines"]:
                row = rows[i - 1]
                self.assertFalse(row["blocked"])
                self.assertEqual(row["song"], t["song"])
                self.assertEqual(row["version"], t["version"])
