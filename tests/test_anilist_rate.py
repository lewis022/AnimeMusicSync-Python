import hashlib
import sys
import unittest
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.sources import anilist_rate as rate
from animemusicsync.sources import season


class RateTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.gate = rate.Gate()
        clock = patch.object(rate, "time")
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.clock.time.return_value = 1000
        self.clock.monotonic.return_value = 100

    def test_exhaust_and_restart(self) -> None:
        send = Mock(side_effect=rate.Limited({}))
        other = Mock()
        with self.assertRaises(rate.Paused):
            self.gate.read(self.root, send, Mock(), other)
        self.assertEqual(send.call_count, 4)
        other.assert_called_once()
        self.assertEqual(
            [c.args[0] for c in self.clock.sleep.call_args_list], [65, 130, 260]
        )
        rate.Gate().read(self.root, lambda: ("ok", {}), Mock())
        self.clock.sleep.assert_called_with(520)
        self.assertFalse((self.root / "anilist.retry").exists())

    def test_quota(self) -> None:
        for headers, wait in [
            ({}, 3),
            ({"X-RateLimit-Limit": "10"}, 6),
            ({"X-RateLimit-Remaining": "1"}, 30),
            ({"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1060"}, 61),
        ]:
            self.gate.read(self.root, Mock(return_value=("ok", headers)), Mock())
            self.gate.read(self.root, Mock(return_value=("ok", {})), Mock())
            self.clock.sleep.assert_called_with(wait)

    def test_headers(self) -> None:
        self.assertEqual(
            rate.delay({"Retry-After": "12", "X-RateLimit-Reset": "1020"}, 0), 21
        )
        self.assertEqual(
            rate.delay({"Retry-After": "nan", "X-RateLimit-Reset": "bad"}, 1), 130
        )

    def test_legacy(self) -> None:
        marker = self.root / "STOP"
        for entry in ([429, season.CAL], [403, season.ANI], [503, season.ANI]):
            marker.write_bytes(season.encode(entry))
            self.assertTrue(season.stopped(self.root))
        marker.write_bytes(season.encode([429, season.ANI]))
        self.assertFalse(season.stopped(self.root))
        self.assertTrue((self.root / "anilist.retry").exists())

    def test_fetch(self) -> None:
        headers = Message()
        headers["Retry-After"] = "10"
        error = HTTPError(season.ANI, 429, "", headers, None)
        ok = MagicMock()
        ok.__enter__.return_value.read.return_value = b'{"data":{}}'
        ok.__enter__.return_value.headers = {}
        cache = season.Cache(self.root)
        other = Mock()
        with (
            patch.object(season, "gate", self.gate),
            patch.object(season, "urlopen", side_effect=[error, ok]) as request,
        ):
            cache.fetch(season.ANI, "page", other)
            self.clock.sleep.assert_called_once_with(11)
            other.assert_called_once()
            self.assertEqual(cache.fetch(season.ANI, "page"), '{"data":{}}')
            self.assertEqual(request.call_count, 2)
            self.assertFalse((self.root / "STOP").exists())

    def test_prefetch_preserves_historical_cache(self) -> None:
        url = season.CAL + "TitleLookup&TID=*&Fields=TID,Title"
        cache = season.Cache(self.root, refresh_before=1000)
        old = self.root / hashlib.sha256(season.encode([url, ""])).hexdigest()
        old.write_text("historical", encoding="utf8")
        error = HTTPError(season.ANI, 429, "", Message(), None)

        def response(body: bytes) -> MagicMock:
            result = MagicMock()
            result.__enter__.return_value.read.return_value = body
            result.__enter__.return_value.headers = {}
            return result

        with (
            patch.object(season, "gate", self.gate),
            patch.object(season, "time"),
            patch.object(
                season,
                "urlopen",
                side_effect=[
                    error,
                    response(b"atlas"),
                    response(b"<root><Code>200</Code></root>"),
                    response(b'{"errors":["stop"]}'),
                ],
            ) as request,
        ):
            with self.assertRaisesRegex(ValueError, "AniList"):
                season.acquire(cache, "2021-spring")
            urls = [c.args[0].full_url for c in request.call_args_list]
            self.assertEqual(
                urls,
                [
                    season.ANI,
                    "https://oto-atlas.com/ja/anime/seasons/2021-spring/",
                    url,
                    season.ANI,
                ],
            )
            self.assertEqual(season.Cache(self.root, True).fetch(url), "historical")
            self.assertIn("200", cache.fetch(url))
