import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music import difference as d
from animemusicsync.apple_music.delivery import Target, session_id
from animemusicsync.apple_music.session import Stop
from animemusicsync.export.preview import Recording

A = Recording("1", "Blue", "A", "LP", "JPAAA2100001", 182000)
B = Recording("2", "Green", "B", "EP", "JPAAA2100002", 224000)
C = Recording("3", "Amber", "C", "Single", "JPAAA2100003", 193000)


class DifferenceTests(unittest.TestCase):
    def test_insertions_and_reordering(self) -> None:
        diff = d.compare_recordings((A, C), (A, B, C))
        self.assertEqual(diff.changes, (d.Change("新增", None, 2),))
        self.assertTrue(diff.append_only)
        self.assertEqual(diff.old + diff.additions, (A, C, B))
        repeated = d.compare_recordings(diff.old + diff.additions, diff.new)
        self.assertEqual(repeated.changes, ())
        self.assertTrue(repeated.reordered)
        self.assertFalse(repeated.append_only)
        self.assertFalse(d.compare_recordings((A, B), (A, B)).changes)

    def test_same_recording_and_different_versions(self) -> None:
        edition = replace(A, id="4", album="Reissue")
        tv = replace(B, name="Blue (TV Size)", artist=A.artist, duration=90000)
        for old, new, label in [
            (A, edition, "同录音异版"),
            (tv, A, "完整版候选"),
            (A, tv, "版本待核"),
            (A, replace(A, name="New name"), "元数据变化"),
        ]:
            diff = d.compare_recordings((old,), (new,))
            self.assertEqual(diff.changes, (d.Change(label, 1, 1),))
            self.assertFalse(diff.append_only)
            self.assertFalse(diff.additions)

    def test_collision_and_manual_songs(self) -> None:
        other = replace(B, name=A.name)
        diff = d.compare_recordings((A,), (other,))
        self.assertEqual(
            diff.changes, (d.Change("新增", None, 1), d.Change("仅原单有", 1, None))
        )
        self.assertFalse(diff.append_only)
        alt = replace(other, artist=A.artist)
        ambiguous = d.compare_recordings(
            (A,), (alt, replace(C, name=A.name, artist=A.artist))
        )
        self.assertEqual([c.label for c in ambiguous.changes], ["多版本待核"] * 3)
        self.assertFalse(d.compare_recordings((A,), (A, alt)).additions)

    def test_fail_closed(self) -> None:
        for old, new in [
            ((A, A), (A,)),
            ((A,), ()),
            ((A,), (A, A)),
            ((A,), (replace(B, id=A.id),)),
            ((A,), (replace(B, isrc=""),)),
            ((A,), (A, replace(A, id="5"))),
        ]:
            with self.assertRaises(Stop):
                d.compare_recordings(old, new)

    def test_session_and_catalog(self) -> None:
        h = {"Music-User-Token": "mock"}
        target = Target("p.x", "Test")
        session = session_id(h)
        with (
            patch.object(d, "cn_headers", return_value=h),
            patch.object(d, "_get") as fetch,
            patch.object(d, "snapshot", return_value=("Test", ["1"], 1)) as snap,
        ):
            with self.assertRaises(Stop):
                d.inspect_playlist("other", target, (A, B))
            snap.assert_not_called()
            with self.assertRaises(Stop):
                d.inspect_playlist(session, Target("p.x", "renamed"), (A, B))
            fetch.assert_not_called()
            rows = [
                dict(
                    type="songs",
                    id=t.id,
                    attributes=dict(
                        playParams=dict(id=t.id),
                        name=t.name,
                        artistName=t.artist,
                        albumName=t.album,
                        isrc=t.isrc,
                        durationInMillis=t.duration,
                    ),
                )
                for t in (B, A)
            ]
            fetch.return_value = {"data": rows}
            self.assertEqual(
                d.inspect_playlist(session, target, (A, B)).additions, (B,)
            )
            fetch.assert_called_once_with("/v1/catalog/cn/songs?ids=1,2", h)
            with self.assertRaises(Stop):
                d.inspect_playlist(session, target, (A, replace(B, album="changed")))
            for invalid in (rows[:1], rows + rows):
                fetch.return_value = {"data": invalid}
                with self.assertRaises(Stop):
                    d.inspect_playlist(session, target, (A, B))
            fetch.side_effect = Stop("429")
            fetch.reset_mock()
            with self.assertRaisesRegex(Stop, "429"):
                d.inspect_playlist(session, target, (A, B))
            fetch.assert_called_once()
