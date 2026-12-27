import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.seasonal import (
    apply_credit,
    period_key,
    prepare,
    verified_credits,
)
from animemusicsync.matching.recordings import signed_by
from animemusicsync.sources.season import Row


class SeasonTests(unittest.TestCase):
    def test_period(self) -> None:
        self.assertEqual(
            [period_key(2022, m) for m in [1, 4, 7, 10]],
            ["2022-winter", "2022-spring", "2022-summer", "2022-fall"],
        )
        for year, month in ((2022, 2), (0, 4), (9999, 10)):
            with self.assertRaises(ValueError):
                period_key(year, month)

    def test_stop_before_auth(self) -> None:
        with (
            TemporaryDirectory() as folder,
            patch("animemusicsync.cli.seasonal.cn_headers") as login,
        ):
            home = Path(folder)
            (home / "raw").mkdir()
            (home / "raw/STOP").touch()
            with self.assertRaises(Stop):
                prepare(home, 2021, 4, lambda _: None)
            login.assert_not_called()

    def test_validate_session_before_source(self) -> None:
        with (
            TemporaryDirectory() as folder,
            patch(
                "animemusicsync.cli.seasonal.cn_headers", side_effect=Stop("no login")
            ),
            patch("animemusicsync.cli.seasonal.generate") as source,
        ):
            with self.assertRaises(Stop):
                prepare(Path(folder), 2021, 4, lambda _: None)
            source.assert_not_called()

    def test_rules(self) -> None:
        root = Path(__file__).resolve().parent / "fixtures"
        proofs = json.loads((root / "2021-spring-catalog.json").read_bytes())
        for row in proofs:
            self.assertTrue(row["release"].startswith("https://"))
            self.assertTrue(row["album_id"].isdecimal())
            self.assertNotIn("song_id", row)

    def test_release_credits_have_narrow_scope(self) -> None:
        path = Path(__file__).parent / "fixtures/verified-credits.json"
        proofs = verified_credits(path.parent)
        with TemporaryDirectory() as tmp:
            copy = Path(tmp) / path.name
            for invalid in ([proofs[0], proofs[0]], [dict(proofs[0], song_id="123")]):
                copy.write_text(json.dumps(invalid), encoding="utf-8")
                with self.assertRaises(ValueError):
                    verified_credits(copy.parent)
        keys: set[tuple[str, ...]] = set()
        for proof in proofs:
            key = tuple(proof[k] for k in ("period", "work", "title", "role", "artist"))
            self.assertNotIn(key, keys)
            keys.add(key)
            self.assertNotIn("song_id", proof)
            self.assertNotIn("isrc", proof)
            self.assertTrue(proof["release"].startswith("https://"))
            use: Row = {k: proof[k] for k in ("work", "title", "role", "artist")}
            use.update(
                episodes=proof.get("episodes", []),
                line=1,
                blocked="对照差异" if "alternate" in proof else "",
                term="original",
            )
            other = dict(use, artist=proof.get("alternate", ""))
            if proof["title"] == "1":
                other.update(title="１", work="モブサイコ100 III")
            comparison: Row = dict(
                input=other,
                review_indices=[0],
                other_title_indices=[],
                review_signed=[],
            )
            for field in ("title", "artist", "work", "role", "episodes"):
                mismatch = dict(use)
                if field == "episodes":
                    if field not in proof:
                        continue
                    mismatch[field] = [999]
                else:
                    mismatch[field] += "x"
                apply_credit(mismatch, [comparison], proof)
                self.assertNotIn("credit_source", mismatch)
            for reason in ("来源作品编号不符", "对照差异"):
                blocked = dict(use, blocked=reason)
                apply_credit(
                    blocked,
                    [
                        comparison,
                        dict(comparison, input=dict(other, artist="第三个署名")),
                    ],
                    proof,
                )
                self.assertEqual(blocked["blocked"], reason)
            apply_credit(use, [comparison], proof)
            self.assertEqual(use["blocked"], "")
            self.assertEqual(use["credit_source"], proof["release"])
            if "compilation" in proof:
                self.assertEqual(use["album_evidence"][0]["id"], proof["compilation"])
            if "catalog_artist" in proof:
                self.assertTrue(
                    signed_by(use, dict(artistName=proof["catalog_artist"]))
                )
                self.assertFalse(signed_by(use, dict(artistName="Other")))
                self.assertEqual(
                    use["term"], proof["title"] + " " + proof["catalog_artist"]
                )
