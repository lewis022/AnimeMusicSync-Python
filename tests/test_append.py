import json
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music import append as a
from animemusicsync.apple_music.delivery import Target, session_id
from animemusicsync.apple_music.difference import compare_recordings
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Recording

A, B, C = (
    Recording(str(i), n, n, "LP", f"JPAAA210000{i}", 181000)
    for i, n in enumerate(("Blue", "Gold", "Red"), 1)
)
H = {"Music-User-Token": "test-user"}
S = session_id(H)
T = Target("p.mock", "Test")
D = compare_recordings((A, C), (A, B, C))
P = a.AppendPlan(S, T, D)
OLD = ("Test", ["1", "3"], 1)
NEW = ("Test", ["1", "3", "2"], 1)


class AppendTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inspect = self.enterContext(
            patch.object(a, "inspect_playlist", return_value=D)
        )
        self.headers = self.enterContext(patch.object(a, "cn_headers", return_value=H))
        self.snap = self.enterContext(
            patch.object(a, "snapshot", side_effect=[OLD, NEW])
        )
        self.opener = self.enterContext(patch.object(a, "build_opener")).return_value
        self.opener.open.return_value.__enter__.return_value.status = 204

    def test_one_request_restart_and_no_library_import(self) -> None:
        self.assertEqual(a.append_once(self.root, P, confirmed=True), 3)
        self.opener.open.assert_called_once()
        req = self.opener.open.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(
            req.full_url,
            "https://api.music.apple.com/v1/me/library/playlists/p.mock/tracks",
        )
        self.assertEqual(json.loads(req.data), {"data": [{"type": "songs", "id": "2"}]})
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=True)
        self.assertIsNone(a.verify_pending(self.root, S, T))
        self.opener.open.assert_called_once()
        for f in self.root.rglob("*.json"):
            self.assertNotIn("test-user", f.read_text())

    def test_confirmation_and_diff(self) -> None:
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=False)
        for diff in (
            compare_recordings((A,), (A,)),
            compare_recordings((A, C), (A, B)),
            compare_recordings((C, A), (A, B, C)),
            replace(D, changes=()),
        ):
            with self.assertRaises(Stop):
                a.append_once(self.root, replace(P, diff=diff), confirmed=True)
        self.inspect.assert_not_called()
        self.opener.open.assert_not_called()

    def test_stale(self) -> None:
        self.inspect.return_value = compare_recordings((A, B, C), (A, B, C))
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=True)
        self.inspect.return_value = D
        self.headers.return_value = {"Music-User-Token": "changed"}
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=True)
        self.headers.return_value = H
        self.snap.side_effect = [NEW, ("changed", OLD[1], 1)]
        for _ in range(2):
            with self.assertRaises(Stop):
                a.append_once(self.root, P, confirmed=True)
        self.opener.open.assert_not_called()

    def test_timeout_late_readback_and_blocked_resend(self) -> None:
        self.opener.open.side_effect = TimeoutError()
        self.snap.side_effect = [OLD, OLD, ("Test", ["1", "2", "3"], 1), NEW]
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=True)
        with self.assertRaises(Stop):
            a.append_once(self.root, P, confirmed=True)
        with self.assertRaises(Stop):
            a.verify_pending(self.root, S, T)
        self.assertEqual(a.verify_pending(self.root, S, T), 3)
        self.opener.open.assert_called_once()

    def test_next_round_only_accepts_exact_verified_order(self) -> None:
        extra = Recording("4", "White", "Band", "EP", "JPAAA2100004", 178000)
        next_diff = compare_recordings((A, C, B), (A, B, extra, C))
        self.assertFalse(a.can_append(self.root, T, next_diff))
        a.append_once(self.root, P, confirmed=True)
        self.assertTrue(a.can_append(self.root, T, next_diff))
        for target in (Target("p.other", "Test"), Target(T.id, "changed")):
            self.assertFalse(a.can_append(self.root, target, next_diff))
        for old in ((B, C, A), (C, A, B)):
            self.assertFalse(
                a.can_append(self.root, T, compare_recordings(old, next_diff.new))
            )
        self.inspect.return_value = next_diff
        self.snap.side_effect = [NEW, ("Test", ["1", "3", "2", "4"], 1)]
        self.assertEqual(
            a.append_once(self.root, a.AppendPlan(S, T, next_diff), confirmed=True), 4
        )
        self.assertEqual(
            json.loads(self.opener.open.call_args.args[0].data),
            {"data": [{"type": "songs", "id": "4"}]},
        )

    def test_rate_limit(self) -> None:
        self.opener.open.side_effect = HTTPError("mock", 429, "", None, None)  # type: ignore[arg-type]
        with self.assertRaisesRegex(Stop, "限流"):
            a.append_once(self.root, P, confirmed=True)
        self.snap.assert_called_once()
        self.opener.open.assert_called_once()
