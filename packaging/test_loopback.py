"""Standalone loopback-only integration test, outside the socket-free unit suite."""

import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.browser import authorize


class Loopback(unittest.TestCase):
    def test_callback(self) -> None:
        def client(url: str) -> list[int]:
            parts = urlsplit(url)
            self.assertEqual(parts.hostname, "127.0.0.1")
            statuses = []
            for method, path, origin in [
                ("GET", parts.path, ""),
                ("POST", parts.path, "https://example.invalid"),
                ("POST", "/wrong", "http://" + parts.netloc),
                ("POST", parts.path, "http://" + parts.netloc),
            ]:
                with closing(
                    HTTPConnection("127.0.0.1", parts.port, timeout=3)
                ) as conn:
                    conn.request(
                        method,
                        path,
                        body="synthetic" if method == "POST" else None,
                        headers={"Origin": origin},
                    )
                    reply = conn.getresponse()
                    statuses.append(reply.status)
                    reply.read()
            return statuses

        with ThreadPoolExecutor(max_workers=1) as pool:

            def launch(url: str) -> bool:
                self.future = pool.submit(client, url)
                return True

            with patch("webbrowser.open", launch):
                self.assertEqual(authorize("fake.project.test"), "synthetic")
            self.assertEqual(self.future.result(), [200, 403, 403, 204])


if __name__ == "__main__":
    unittest.main()
