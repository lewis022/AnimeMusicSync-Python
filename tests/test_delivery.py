import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music import delivery as d
from animemusicsync.apple_music.create import PLAYLISTS
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Recording
from animemusicsync.sources.season import Row

HEADERS = {"Music-User-Token": "test-only"}
TARGET = d.Target("p.folder", "anime_song")
TRACK = Recording("42", "Title", "Artist", "Album", "CODE", 200000)


class DeliveryTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.plan = d.Plan(
            "2021-spring", "Spring", TARGET, (TRACK,), d.session_id(HEADERS)
        )
        self.auth = self.enterContext(
            patch.object(d, "cn_headers", return_value=HEADERS)
        )
        self.get = self.enterContext(patch.object(d, "_get", side_effect=self.fetch))
        self.post = self.enterContext(
            patch.object(d, "post_playlist", return_value=(201, "p.new"))
        )
        self.existing: list[Row] = []
        self.parent = TARGET.id
        self.public = False
        self.catalog = "42"

    def fetch(self, path: str, h: dict[str, str]) -> Row:
        self.assertEqual(h, HEADERS)
        if path.startswith(d.FOLDERS + "?"):
            return dict(
                data=[
                    dict(
                        id=TARGET.id,
                        type="library-playlist-folders",
                        attributes=dict(name=TARGET.name),
                    )
                ]
            )
        if "/children?" in path:
            return dict(data=[])
        if path.startswith("/v1/catalog/cn/songs?ids="):
            return dict(
                data=[
                    dict(
                        type="songs",
                        id=t.id,
                        attributes=dict(
                            playParams=dict(id=t.id),
                            isrc=t.isrc,
                            name=t.name,
                            albumName=t.album,
                            artistName=t.artist,
                            durationInMillis=t.duration,
                        ),
                    )
                    for t in self.plan.tracks
                    if t.id in path.split("=")[1].split(",")
                ]
            )
        if path.startswith(PLAYLISTS + "?"):
            return dict(data=self.existing)
        if "/tracks?" in path:
            return dict(
                data=[
                    dict(
                        type="library-songs",
                        attributes=dict(playParams=dict(catalogId=self.catalog)),
                    )
                ]
            )
        self.assertEqual(path.split("?")[0], PLAYLISTS + "/p.new")
        return dict(
            data=[
                dict(
                    type="library-playlists",
                    id="p.new",
                    attributes=dict(name="Spring", isPublic=self.public),
                    relationships=dict(parent=dict(data=[dict(id=self.parent)])),
                )
            ]
        )

    def test_once(self) -> None:
        self.assertEqual(d.destinations()[1][1], TARGET)
        for confirmed in (True, False, True):
            self.assertIn(
                "曲序一致", d.deliver(self.home, self.plan, confirmed=confirmed)
            )
        self.post.assert_called_once_with(self.plan.approval()["request"], HEADERS)
        for file in self.home.rglob("*.json"):
            self.assertNotIn("test-only", file.read_text())

    def test_cancel_conflict_stale_and_account_change(self) -> None:
        with self.assertRaises(Stop):
            d.deliver(self.home, self.plan, confirmed=False)
        self.existing = [dict(id="p.old", attributes=dict(name=" ＳＰＲＩＮＧ "))]
        with self.assertRaisesRegex(Stop, "同名"):
            d.deliver(self.home, self.plan, confirmed=True)
        self.existing = []
        with self.assertRaisesRegex(Stop, "曲目"):
            d.deliver(
                self.home,
                replace(self.plan, tracks=(replace(TRACK, album="changed"),)),
                confirmed=True,
            )
        self.auth.side_effect = [HEADERS, {"Music-User-Token": "other"}]
        with self.assertRaisesRegex(Stop, "登录"):
            d.deliver(self.home, self.plan, confirmed=True)
        self.post.assert_not_called()

    def test_uncertain(self) -> None:
        self.post.side_effect = Stop("timeout")
        with self.assertRaisesRegex(Stop, "timeout"):
            d.deliver(self.home, self.plan, confirmed=True)
        with self.assertRaisesRegex(Stop, "重发"):
            d.deliver(self.home, self.plan, confirmed=True)
        self.existing = [dict(id="p.new", attributes=dict(name="Spring"))]
        self.assertIn("曲序一致", d.deliver(self.home, self.plan, confirmed=False))
        self.post.assert_called_once()

    def test_root_and_mismatches(self) -> None:
        plan = replace(self.plan, folder=d.destinations()[1][0])
        for self.parent, self.public, self.catalog in [
            (TARGET.id, False, "42"),
            (d.ROOT_ID, True, "42"),
            (d.ROOT_ID, False, "43"),
        ]:
            with self.assertRaisesRegex(Stop, "未核对"):
                d.deliver(self.home, plan, confirmed=True)
        self.catalog = "42"
        self.assertIn("资料库顶层", d.deliver(self.home, plan, confirmed=False))
        self.post.assert_called_once()

    def test_pages(self) -> None:
        first = dict(
            data=[dict(id="p.one", attributes=dict(name="a"))],
            next=PLAYLISTS + "?offset=1",
        )
        self.get.side_effect = [
            first,
            dict(data=[]),
            dict(first, next="https://example.org/?offset=1"),
        ]
        self.assertEqual(len(d.pages(PLAYLISTS, HEADERS)), 1)
        with self.assertRaises(Stop):
            d.pages(PLAYLISTS, HEADERS)
