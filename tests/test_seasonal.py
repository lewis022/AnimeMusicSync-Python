import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.session import Stop
from animemusicsync.cli.seasonal import period_key, prepare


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
