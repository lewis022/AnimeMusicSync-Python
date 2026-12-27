import sys
import unittest
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.create import payload, post_playlist, send_once
from animemusicsync.apple_music.session import Stop


class CreateTests(unittest.TestCase):
    def test_repeat_and_unknown(self) -> None:
        plan = payload("p.x", "name", "desc", ("1", "2"))
        for outcome in ((201, "p.new"), (429, ""), TimeoutError()):
            with TemporaryDirectory() as tmp:
                send = Mock(side_effect=[outcome])

                def run(send: Mock = send) -> str:
                    return send_once(Path(tmp), plan, plan, {"conflicts": 0}, send)

                if outcome == (201, "p.new"):
                    self.assertEqual(run(), "p.new")
                else:
                    with self.assertRaises((Stop, TimeoutError)):
                        run()
                with self.assertRaises(Stop):
                    run()
                send.assert_called_once()

    def test_scope(self) -> None:
        send = Mock()
        with TemporaryDirectory() as tmp:
            for account, count in (("B", 0), ("A", 1)):
                with self.assertRaises(Stop):
                    send_once(
                        Path(tmp),
                        {"account": "A"},
                        {"account": account},
                        {"conflicts": count},
                        send,
                    )
            send.assert_not_called()
        with self.assertRaises(Stop):
            payload("p.x", "name", "desc", ("1", "1"))

    def test_no_retry(self) -> None:
        with patch("animemusicsync.apple_music.create.build_opener") as build:
            op = build.return_value.open
            op.side_effect = HTTPError("u", 429, "limited", Message(), None)
            self.assertEqual(
                post_playlist(payload("p.x", "name", "desc", ("1", "2")), {}), (429, "")
            )
            op.assert_called_once()
            self.assertEqual(op.call_args.args[0].get_method(), "POST")
