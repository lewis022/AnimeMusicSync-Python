import json
import sys
import unittest
from email.message import Message
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.sources.compare import compare, holdout, ranking
from animemusicsync.sources.draft import episodes, parse
from animemusicsync.sources.freeze import digest, freeze, read_frozen
from animemusicsync.sources.season import ANI, Cache, Row, encode

APP = Path(__file__).resolve().parents[1]


class SeasonTest(unittest.TestCase):
    def test_episodes(self) -> None:
        self.assertEqual(episodes("#2～#10、#12、特別編", {1, 2, 5, 12}), [2, 5, 12])
        self.assertEqual(episodes("#13～", {1, 2, 3}), [])
        self.assertIsNone(episodes("特別編", {1}))
        self.assertIsNone(episodes("#1", set()))

    def test_performance_changes(self) -> None:
        rows = parse("*挿入歌｢同曲」\n:歌(#3):A\n:歌(#4):A、B\n:使用話数:#3、#4")
        self.assertEqual(
            [(r["role"], r["artist"], r["note"]) for r in rows],
            [("IN", "A", "#3"), ("IN", "A、B", "#4")],
        )

    def test_special_ed(self) -> None:
        rows = parse(
            "*オープニングテーマ「名」\n:歌:A\n-#1はオープニングテーマなし、エンディングテーマとして使用"
        )
        self.assertEqual(rows[-1]["note"], "#1")
        self.assertEqual(rows[-1]["role"], "ED")

    def test_no_title_only_match(self) -> None:
        c = dict(work="a", role="OP", title="test", artist="a")
        d = dict(aliases={}, candidates=[c])
        result = compare(
            d, [dict(c, artist="b"), dict(c, work="b"), dict(c, role="IN")]
        )
        self.assertEqual(result[0]["usage"], [0])
        self.assertFalse(result[0]["signed"])
        self.assertFalse(result[1]["usage"])
        self.assertFalse(result[2]["usage"])

    def test_ranking_inserts(self) -> None:
        html = '<h2><a href="/ja/anime/123/">番</a></h2><p class="mt0 dib">挿入歌 3</p><p>「題」</p><p>人</p>'
        self.assertEqual(ranking(html)[0]["role"], "IN")

    def test_stop_marker(self) -> None:
        with (
            TemporaryDirectory() as tmp,
            patch(
                "animemusicsync.sources.season.urlopen",
                side_effect=HTTPError(ANI, 429, "", Message(), None),
            ) as request,
        ):
            with self.assertRaises(HTTPError):
                Cache(Path(tmp)).fetch(ANI)
            with self.assertRaises(RuntimeError):
                Cache(Path(tmp)).fetch(ANI)
            request.assert_called_once()

    def test_freeze_before_comparison(self) -> None:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = Cache(root, True)
            with self.assertRaises(FileNotFoundError):
                holdout(root, cache)
            with (
                patch(
                    "animemusicsync.sources.freeze.acquire",
                    return_value=dict(media=[], titles=[], atlas=[]),
                ),
                patch(
                    "animemusicsync.sources.freeze.make_draft",
                    side_effect=[{"period": "a"}, {"period": "b"}],
                ),
            ):
                freeze(cache, dict(period="a"), root)
                with self.assertRaises(ValueError):
                    freeze(cache, dict(period="b"), root)
            self.assertEqual(read_frozen(root)["period"], "a")
            (root / "draft.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                holdout(root, cache)
            self.assertEqual(cache.requests, 0)

    @unittest.skipUnless(
        (APP / "reports/py03/draft.json").exists(), "独立包不含工作区首稿"
    )
    def test_saved_evidence(self) -> None:
        out = APP / "reports/py03"
        draft = read_frozen(out)
        review: Row = json.loads((out / "review.json").read_bytes())
        for data in (draft, review):
            refs = [
                r["ref"]
                for group in data["issues"] + data["candidates"]
                for r in group["rows"]
            ]
            self.assertEqual(len(refs), data["raw"])
            self.assertEqual(len(set(refs)), len(refs))
            for c in data["candidates"]:
                self.assertTrue(c["artist"] and c["title"])
                self.assertTrue(
                    all(
                        str(ep) in data["works"][c["wid"]]["aired"]
                        for ep in c["episodes"]
                    )
                )
        self.assertNotIn(
            "トーキョーワンダー。", [c["title"] for c in review["candidates"]]
        )
        self.assertIn(
            "Bursty Greedy Spider", [c["title"] for c in review["candidates"]]
        )
        self.assertEqual(
            {r["role"] for r in review["candidates"] if r["title"] == "焔の華"}, {"IN"}
        )
        checks = json.loads((out / "comparison.json").read_bytes())
        summary = json.loads((out / "summary.json").read_bytes())
        self.assertEqual(
            digest(encode([c["input"] for c in checks])), summary["holdout_sha256"]
        )
        self.assertEqual(len(checks), summary["review"]["overall"]["total"])
