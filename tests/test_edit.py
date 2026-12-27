import sys
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music import edit as e
from animemusicsync.apple_music import native
from animemusicsync.apple_music.append import AppendPlan, verify_pending
from animemusicsync.apple_music.delivery import Target, session_id
from animemusicsync.apple_music.difference import Change, compare_recordings
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Recording

A, B, C = (
    Recording(str(i), n, "Band", "LP", f"JPAAA210000{i}", 181000)
    for i, n in enumerate(("Blue", "Gold", "Red"), 1)
)
TV = Recording("4", "Red TVsize", "Band", "EP", "JPAAA2100004", 90000)
H = {"Music-User-Token": "session"}
S = session_id(H)
T = Target("p.mock", "Demo")


def plan(*tracks: Recording) -> AppendPlan:
    return AppendPlan(S, T, compare_recordings(tracks, (A, C)))


class EditTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(
            patch.object(
                e, "pages", return_value=[dict(id=T.id, attributes=dict(name=T.name))]
            )
        )
        self.enterContext(
            patch.object(
                e,
                "_get",
                return_value=dict(
                    data=[dict(id=T.id, attributes=dict(isPublic=False))]
                ),
            )
        )
        self.inspect = self.enterContext(patch.object(e, "inspect_playlist"))
        self.headers = self.enterContext(
            patch("animemusicsync.apple_music.append.cn_headers", return_value=H)
        )
        self.snap = self.enterContext(patch.object(e, "snapshot"))
        self.read = self.enterContext(
            patch("animemusicsync.apple_music.append.snapshot")
        )
        self.local = native.Local("A" * 16, ("1" * 16, "2" * 16, "3" * 16, "4" * 16))
        self.match = self.enterContext(
            patch.object(native, "match", return_value=self.local)
        )
        self.remove = self.enterContext(
            patch.object(native, "remove", return_value=True)
        )
        self.post = self.enterContext(patch.object(e, "_post", return_value=204))

    def apply(self, p: AppendPlan, c: Change, after: str) -> str:
        self.inspect.return_value = p.diff
        self.snap.return_value = (T.name, [t.id for t in p.diff.old], 1)
        self.read.return_value = (T.name, list(after), 1)
        return e.edit_once(self.root, p, c, confirmed=True)

    def test_replace_then_remove(self) -> None:
        p = plan(A, TV, B)
        self.assertIn("已追加", self.apply(p, Change("完整版候选", 2, 2), "1423"))
        self.post.assert_called_once_with(T.id, ["3"], H)
        self.remove.assert_not_called()
        self.apply(plan(A, TV, B, C), Change("仅原单有", 2, None), "123")
        self.remove.assert_called_once_with(T, self.local, 2)
        self.apply(plan(A, B, C), Change("仅原单有", 2, None), "13")
        self.assertEqual(self.remove.call_count, 2)
        self.assertFalse(plan(A, C).diff.changes)

    def test_unknown_only_verify(self) -> None:
        p = plan(A, B, C)
        c = Change("仅原单有", 2, None)
        self.remove.side_effect = TimeoutError()
        with self.assertRaises(Stop):
            self.apply(p, c, "123")
        with self.assertRaises(Stop):
            self.apply(p, c, "13")
        self.assertEqual(verify_pending(self.root, S, T), 2)
        with self.assertRaises(Stop):
            self.apply(p, c, "13")
        self.remove.assert_called_once()

    def test_blocked(self) -> None:
        p = plan(A, B, C)
        c = Change("仅原单有", 2, None)
        with self.assertRaises(Stop):
            e.edit_once(self.root, p, c, confirmed=False)
        with self.assertRaises(Stop):
            self.apply(p, Change("仅原单有", 1, None), "13")
        with self.assertRaises(Stop):
            self.apply(plan(B), Change("仅原单有", 1, None), "")
        self.headers.return_value = {"Music-User-Token": "changed"}
        with self.assertRaises(Stop):
            self.apply(p, c, "13")
        self.headers.return_value = H
        self.match.side_effect = Stop("stale")
        with self.assertRaises(Stop):
            self.apply(p, c, "13")
        self.remove.assert_not_called()
        self.post.assert_not_called()

    def test_duplicate_public_and_platform(self) -> None:
        p = plan(A, B, C)
        c = Change("仅原单有", 2, None)
        with patch.object(sys, "platform", "linux"), self.assertRaises(Stop):
            self.apply(p, c, "13")
        rows = [
            dict(id=id_, attributes=dict(name=T.name)) for id_ in (T.id, "p.duplicate")
        ]
        with patch.object(e, "pages", return_value=rows), self.assertRaises(Stop):
            self.apply(p, c, "13")
        rows = [dict(id=T.id, attributes=dict(isPublic=True))]
        with (
            patch.object(e, "_get", return_value=dict(data=rows)),
            self.assertRaises(Stop),
        ):
            self.apply(p, c, "13")
        self.match.assert_not_called()
        self.remove.assert_not_called()
        self.post.assert_not_called()

    def test_shared_pending_guard(self) -> None:
        p = plan(A, B, C)
        c = Change("仅原单有", 2, None)
        with self.assertRaises(Stop):
            self.apply(p, c, "123")
        with self.assertRaises(Stop):
            self.apply(plan(A, TV, B), Change("完整版候选", 2, 2), "1423")
        self.remove.assert_called_once()
        self.post.assert_not_called()

    def test_windows_confirmed_flow(self) -> None:
        remove = Mock(return_value=True)
        with (
            patch.object(sys, "platform", "win32"),
            patch(
                "animemusicsync.apple_music.web_edit.windows",
                side_effect=lambda *args: nullcontext(remove),
            ) as browser,
        ):
            self.apply(plan(A, TV, B), Change("完整版候选", 2, 2), "1423")
            self.post.assert_called_once_with(T.id, ["3"], H)
            remove.assert_not_called()
            self.apply(plan(A, TV, B, C), Change("仅原单有", 2, None), "123")
            browser.assert_called_with(T, (A, TV, B, C), 2)
            self.apply(plan(A, B, C), Change("仅原单有", 2, None), "13")
            self.assertEqual(remove.call_count, 2)
            self.match.assert_not_called()
            self.remove.assert_not_called()
            self.assertFalse(plan(A, C).diff.changes)

    def test_windows_fail_closed(self) -> None:
        change = Change("仅原单有", 2, None)
        with (
            patch.object(sys, "platform", "win32"),
            patch(
                "animemusicsync.apple_music.web_edit.windows",
                side_effect=Stop("unavailable"),
            ),
        ):
            with self.assertRaises(Stop):
                self.apply(plan(A, B, C), change, "123")
            self.assertFalse(list(self.root.rglob("pending.json")))
        remove = Mock(side_effect=TimeoutError())
        with (
            patch.object(sys, "platform", "win32"),
            patch(
                "animemusicsync.apple_music.web_edit.windows",
                side_effect=lambda *args: nullcontext(remove),
            ),
        ):
            with self.assertRaises(Stop):
                self.apply(plan(A, B, C), change, "123")
            with self.assertRaises(Stop):
                self.apply(plan(A, B, C), change, "13")
            self.assertEqual(verify_pending(self.root, S, T), 2)
            remove.assert_called_once()
            self.remove.assert_not_called()
            self.post.assert_not_called()

    def test_late_sync(self) -> None:
        with self.assertRaises(Stop):
            self.apply(plan(A, TV, B), Change("完整版候选", 2, 2), "142")
        self.remove.assert_not_called()
        self.read.return_value = (T.name, list("1423"), 1)
        self.assertEqual(verify_pending(self.root, S, T), 4)


class NativeTests(unittest.TestCase):
    def test_exact(self) -> None:
        sample = "A" * 16 + "\n" + "1" * 16 + "\tBlue\tBand\tLP\t181000"
        with patch.object(native, "_run", return_value=sample):
            self.assertEqual(native.match(T, (A,)).ids, ("1" * 16,))
            with self.assertRaises(Stop):
                native.match(T, (B,))
