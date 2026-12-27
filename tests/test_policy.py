import sys
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from animemusicsync.policy import (
    Action,
    Album,
    AuthEvent,
    Candidate,
    Credit,
    Format,
    Season,
    SongUse,
    State,
    WriteScope,
    clear_local_auth,
    group_credits,
    next_action,
    preferred,
    storefront,
)


class PolicyTest(unittest.TestCase):
    def test_quarter(self) -> None:
        month: Any
        for month in range(1, 13):
            if month in (1, 4, 7, 10):
                self.assertEqual(Season(2021, month).month, month)
            else:
                with self.assertRaises(ValueError):
                    Season(2021, month)
        for month in (True, 1.0, "4", 0, 13):
            with self.assertRaises(ValueError):
                Season(2021, month)

    def test_cn_only(self) -> None:
        self.assertEqual(storefront("CN"), "cn")
        for region in ("jp", "us", "", "cn/jp"):
            with self.assertRaises(ValueError):
                storefront(region)

    def test_version_before_artwork(self) -> None:
        tv = Candidate("1", "cn", Format.TV_SIZE, Album.ANIME_COVER, True)
        full = replace(
            tv, catalog_id="2", version=Format.FULL, album=Album.VERIFIED_COMPILATION
        )
        for order in ([tv, full], [full, tv]):
            self.assertEqual(preferred(order), full)
        self.assertEqual(preferred([tv]), tv)

    def test_reject_unverified_and_foreign(self) -> None:
        c = Candidate("1", "cn", Format.FULL, Album.ORIGINAL_SINGLE, True)
        self.assertIsNone(
            preferred(
                [
                    replace(c, verified_performance=False),
                    replace(c, region="jp"),
                    replace(c, unresolved_conflict=True),
                    replace(c, catalog_id=""),
                ]
            )
        )
        self.assertIsNone(preferred([]))

    def test_album_priority_and_stable_tie(self) -> None:
        c = Candidate("1", "cn", Format.FULL, Album.ANIME_COVER, True)
        previous = replace(c, album=Album.VERIFIED_COMPILATION)
        for album in (Album.ORIGINAL_SINGLE, Album.ARTIST_ALBUM, Album.ANIME_COVER):
            new = replace(c, album=album)
            self.assertEqual(preferred([previous, new]), new)
            previous = new
        self.assertEqual(preferred([replace(c, catalog_id="2"), c]), c)

    def test_preserve_login(self) -> None:
        for event in (
            AuthEvent.TIMEOUT,
            AuthEvent.RATE_LIMIT,
            AuthEvent.UNEXPLAINED_DENIAL,
            AuthEvent.VALID,
        ):
            self.assertFalse(clear_local_auth(event))
        for event in (AuthEvent.EXPIRED, AuthEvent.REVOKED, AuthEvent.LOGOUT):
            self.assertTrue(clear_local_auth(event))


class WriteTest(unittest.TestCase):
    scope = WriteScope("a", Season(2021, 4), "new", ("1", "2"), "run1")

    def test_incomplete(self) -> None:
        with self.assertRaises(ValueError):
            replace(self.scope, tracks=())
        with self.assertRaises(ValueError):
            replace(self.scope, account=" ")

    def test_approval_is_specific(self) -> None:
        s = self.scope
        for approval in (
            None,
            replace(s, account="b"),
            replace(s, season=Season(2021, 7)),
            replace(s, target="other"),
            replace(s, tracks=("1",)),
            replace(s, operation_id="run2"),
        ):
            for state in State:
                self.assertIs(next_action(s, approval, state, "cn"), Action.STOP)
        self.assertIs(next_action(s, s, State.PREPARED, "jp"), Action.STOP)

    def test_no_blind_retry(self) -> None:
        s = self.scope
        for state in (State.UNKNOWN, State.NAME_CONFLICT, State.SENT):
            self.assertIs(next_action(s, s, state, "cn"), Action.READ_BACK)
        for state in (State.PREVIEW, State.RATE_LIMITED, State.VERIFIED):
            self.assertIs(next_action(s, s, state, "cn"), Action.STOP)
        self.assertIs(next_action(s, s, State.PREPARED, "cn"), Action.WRITE)


class CreditTest(unittest.TestCase):
    def test_preserve_uses_and_seasons(self) -> None:
        spring = Season(2021, 4)
        summer = Season(2021, 7)
        op = Credit(spring, "r", "a", SongUse.OPENING, "1")
        ed = replace(op, use=SongUse.SPECIAL_ENDING, episode="2")
        other = replace(op, recording_id="r2")
        reused = replace(op, season=summer)
        self.assertEqual(
            group_credits([op, ed, other, reused]),
            {(spring, "r"): [op, ed], (spring, "r2"): [other], (summer, "r"): [reused]},
        )
        with self.assertRaises(ValueError):
            group_credits([replace(op, recording_id="")])
