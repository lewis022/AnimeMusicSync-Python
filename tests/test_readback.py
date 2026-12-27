import sys
import unittest
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.readback import _get, compare, verify
from animemusicsync.apple_music.session import Stop
from animemusicsync.policy import Action
from animemusicsync.storage.rehearsal import simulate

BASE = "/v1/me/library/playlists/p.test"
META = {
    "data": [
        {"type": "library-playlists", "id": "p.test", "attributes": {"name": "test"}}
    ]
}


def song(value: str) -> dict[str, object]:
    return {"type": "library-songs", "attributes": {"playParams": {"catalogId": value}}}


class ReadbackTests(unittest.TestCase):
    def test_order_and_duplicate(self) -> None:
        for ids in (["1", "2"], ["2", "1"], ["1", "1"], ["1"]):
            fetch = Mock(side_effect=[META, {"data": [song(i) for i in ids]}])
            result = compare("p.test", "test", ["1", "2"], fetch)
            self.assertEqual(result["ordered_ids_match"], ids == ["1", "2"])
            self.assertEqual(result["duplicates"], len(ids) - len(set(ids)))

    def test_pagination(self) -> None:
        page = {
            "data": [song(str(i)) for i in range(100)],
            "next": BASE + "/tracks?offset=100",
        }
        fetch = Mock(
            side_effect=[META, page, {"data": [song(str(i)) for i in range(100, 152)]}]
        )
        result = compare("p.test", "test", [str(i) for i in range(152)], fetch)
        self.assertTrue(result["ordered_ids_match"])
        self.assertEqual(result["pages"], 2)
        fetch.assert_called_with(BASE + "/tracks?limit=100&offset=100")

    def test_refuse_redirect_loop_and_skip(self) -> None:
        for url in (
            "https://example.invalid" + BASE + "/tracks?offset=1",
            BASE + "/tracks?offset=0",
            BASE + "/tracks?offset=2",
            BASE + "/other?offset=1",
        ):
            fetch = Mock(side_effect=[META, {"data": [song("1")], "next": url}])
            with self.assertRaises(Stop):
                compare("p.test", "test", ["1"], fetch)
            self.assertEqual(fetch.call_count, 2)

    def test_target_and_catalog(self) -> None:
        for pid, track in (("p.other", "1"), ("p.test/../", "1"), ("p.test", "")):
            with self.assertRaises(Stop):
                compare(
                    pid,
                    "test",
                    ["1"],
                    Mock(side_effect=[META, {"data": [song(track)]}]),
                )
        self.assertFalse(
            compare(
                "p.test",
                "renamed",
                ["1"],
                Mock(side_effect=[META, {"data": [song("1")]}]),
            )["name_matches"]
        )

    def test_no_retry_or_secret(self) -> None:
        for error in [
            TimeoutError(),
            *(
                HTTPError("private", code, "private", Message(), None)
                for code in (401, 403, 429, 503)
            ),
        ]:
            with patch("animemusicsync.apple_music.readback.build_opener") as build:
                build.return_value.open.side_effect = error
                with self.assertRaises(Stop) as e:
                    _get(BASE, {"Authorization": "private"})
                self.assertNotIn("private", str(e.exception))
                build.return_value.open.assert_called_once()
                self.assertEqual(
                    build.return_value.open.call_args.args[0].get_method(), "GET"
                )

    def test_reject_missing_auth(self) -> None:
        with (
            TemporaryDirectory() as home,
            patch(
                "animemusicsync.apple_music.readback.cn_headers",
                side_effect=Stop("未登录"),
            ),
            patch("animemusicsync.apple_music.readback._get") as fetch,
        ):
            plan = Path(home) / "plan.json"
            plan.write_text('{"ids":["1"],"name":"test","playlist":"p.test"}')
            with self.assertRaises(Stop):
                verify(plan)
            fetch.assert_not_called()

    def test_switch_and_reopen(self) -> None:
        with TemporaryDirectory() as home:
            db = Path(home) / "test.db"
            self.assertEqual(
                simulate(db, "success", active="B", approved="A"), (Action.STOP, 0)
            )
            with self.assertRaises(TimeoutError):
                simulate(db, "timeout", active="A", approved="A")
            self.assertEqual(
                simulate(db, "verified", active="B", approved="A"), (Action.STOP, 0)
            )
            self.assertEqual(
                simulate(db, "success", active="B", approved="B"), (Action.WRITE, 1)
            )
            self.assertEqual(
                simulate(db, "verified", active="A", approved="A"),
                (Action.READ_BACK, 1),
            )
            self.assertEqual(
                simulate(db, "success", active="A", approved="A"), (Action.STOP, 1)
            )
            self.assertEqual(
                simulate(db, "success", active="B", approved="B"), (Action.READ_BACK, 1)
            )
