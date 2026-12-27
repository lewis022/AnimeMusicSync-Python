import sys
import unittest
from collections.abc import Mapping
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.existing import check_existing
from animemusicsync.apple_music.session import FOLDERS, REGION, ROOT, Stop


class ExistingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.auth = Mock()
        self.enterContext(patch("animemusicsync.apple_music.existing.private_provider"))
        self.server = Mock()
        self.headers = {"test": "dummy"}
        self.server.get_headers.return_value = self.headers
        self.enterContext(
            patch.dict(
                sys.modules,
                {
                    "applemusic_mcp": Mock(),
                    "applemusic_mcp.auth": self.auth,
                    "applemusic_mcp.server": self.server,
                },
            )
        )
        self.fetch = Mock(side_effect=["cn", "children"])

    def test_same_session(self) -> None:
        self.assertIn("文件夹列表可读", check_existing(self.fetch))
        self.server.get_headers.assert_called_once_with()
        self.assertEqual(
            [c.args for c in self.fetch.call_args_list],
            [(REGION, self.headers), (FOLDERS, self.headers)],
        )

    def test_missing_never_opens_browser(self) -> None:
        self.auth.has_user_token.return_value = False
        with self.assertRaises(Stop):
            check_existing(self.fetch)
        self.server.get_headers.assert_not_called()
        self.fetch.assert_not_called()

    def test_region_and_limit(self) -> None:
        for first in ("jp", Stop("限流")):
            fetch = Mock(side_effect=[first])
            with self.assertRaises(Stop):
                check_existing(fetch)
            fetch.assert_called_once_with(REGION, self.headers)

    def test_provider_error_hidden(self) -> None:
        self.server.get_headers.side_effect = RuntimeError("dummy-private")
        with self.assertRaises(Stop) as caught:
            check_existing(self.fetch)
        self.assertNotIn("dummy-private", str(caught.exception))
        self.fetch.assert_not_called()


class RootTests(unittest.TestCase):
    def test_root_response_shapes(self) -> None:
        import io
        import json

        from animemusicsync.apple_music.session import read_id

        root = {"type": "library-playlist-folders", "id": "p.playlistsroot"}
        data: Mapping[str, object]
        for data in (
            {"data": [root]},
            {"data": [], "meta": {"filters": {"identity": {"playlistsroot": [root]}}}},
            {"data": []},
            {"data": [dict(root, id="p.other")]},
            {"data": [root, root]},
        ):
            with patch("animemusicsync.apple_music.session.build_opener") as opener:
                opener.return_value.open.return_value = io.BytesIO(
                    json.dumps(data).encode()
                )
                if data == {"data": [root]} or "meta" in data:
                    self.assertEqual(read_id(ROOT, {}), "p.playlistsroot")
                else:
                    with self.assertRaises(Stop):
                        read_id(ROOT, {})

    def test_list_is_not_root(self) -> None:
        import io

        from animemusicsync.apple_music.session import read_id

        with patch("animemusicsync.apple_music.session.build_opener") as opener:
            opener.return_value.open.side_effect = [
                io.BytesIO(b'{"data":[]}'),
                io.BytesIO(
                    b'{"data":[{"type":"library-playlist-folders","id":"p.test"}]}'
                ),
                io.BytesIO(b'{"data":[{"type":"library-playlists","id":"p.item"}]}'),
                io.BytesIO(b'{"data":[{"type":"songs","id":"test"}]}'),
            ]
            self.assertEqual(read_id(FOLDERS, {}), "empty")
            self.assertEqual(read_id(FOLDERS, {}), "children")
            with self.assertRaises(Stop):
                read_id(FOLDERS, {})


class MacIsolationTests(unittest.TestCase):
    def test_old_overrides_cannot_bleed_through(self) -> None:
        import os
        from tempfile import TemporaryDirectory

        from animemusicsync.apple_music.existing import isolate_desktop

        keys = [
            "APPLEMUSIC_USER_TOKEN",
            "APPLEMUSIC_CONFIG_DIR",
            "APPLEMUSIC_CACHE_DIR",
            "APPLEMUSIC_DATA_DIR",
            "APPLEMUSIC_BROWSER_NO_SANDBOX",
        ]
        with (
            TemporaryDirectory() as tmp,
            patch.object(sys, "platform", "darwin"),
            patch.dict(
                os.environ, dict.fromkeys(keys + ["APPLEMUSIC_MCP_HOME"], "old")
            ),
        ):
            target = isolate_desktop(Path(tmp))
            self.assertEqual(os.environ["APPLEMUSIC_MCP_HOME"], str(target))
            if os.name == "posix":
                self.assertEqual(target.stat().st_mode & 0o777, 0o700)
            self.assertFalse(set(keys) & os.environ.keys())
            self.assertEqual(list(target.iterdir()), [])

    def test_fail_closed_if_provider_already_loaded(self) -> None:
        from animemusicsync.apple_music.existing import isolate_desktop

        with (
            patch.object(sys, "platform", "darwin"),
            patch.dict(sys.modules, {"applemusic_mcp": Mock()}),
            self.assertRaises(Stop),
        ):
            isolate_desktop(Path.home())


class LogoutTests(unittest.TestCase):
    def test_logout_requires_isolated_paths_and_verification(self) -> None:
        from tempfile import TemporaryDirectory

        from animemusicsync.apple_music.existing import logout_desktop

        provider = Mock()
        with (
            TemporaryDirectory() as temp,
            patch.object(sys, "platform", "darwin"),
            patch.object(Path, "home", return_value=Path(temp).resolve()),
            patch.dict(sys.modules, {"applemusic_mcp": provider}),
        ):
            base = (
                Path(temp).resolve()
                / "Library"
                / "Application Support"
                / "AnimeMusicSync"
                / "PY02"
            )
            config = base / ".config" / "applemusic-mcp"
            provider.auth.get_config_dir.return_value = config
            provider.paths.config_dir.return_value = config
            provider.browser.PROFILE_DIR = Path(temp).resolve() / "wrong"
            with self.assertRaises(Stop):
                logout_desktop()
            provider.cli.cmd_logout.assert_not_called()
            provider.browser.PROFILE_DIR = base / ".applemusic-mcp" / "chrome"
            provider.cli.cmd_logout.return_value = 0
            provider.auth.has_user_token.return_value = True
            with self.assertRaises(Stop):
                logout_desktop()
            provider.auth.has_user_token.return_value = False
            self.assertIn("已清除", logout_desktop())

    def test_login_never_cleans_shared_keychain(self) -> None:
        from tempfile import TemporaryDirectory

        from animemusicsync.apple_music.existing import provider_login

        provider = Mock()
        with (
            TemporaryDirectory() as temp,
            patch.object(sys, "platform", "darwin"),
            patch.object(Path, "home", return_value=Path(temp).resolve()),
            patch.dict(sys.modules, {"applemusic_mcp": provider}),
        ):
            base = Path.home() / "Library/Application Support/AnimeMusicSync/PY02"
            provider.auth.get_config_dir.return_value = base.parent
            with self.assertRaises(Stop):
                provider_login()
            provider.cli.cmd_login.assert_not_called()
            provider.auth.get_config_dir.return_value = base / ".config/applemusic-mcp"
            provider.cli.cmd_login.return_value = 0
            self.assertEqual(provider_login(), 0)
            self.assertIsNone(provider.auth._keyring)


class WindowsTests(unittest.TestCase):
    def test_windows_isolated(self) -> None:
        import os
        from tempfile import TemporaryDirectory

        from animemusicsync.apple_music.existing import (
            isolate_desktop,
            private_provider,
        )
        from animemusicsync.cli.desktop import LOCAL, LOGIN, LOGOUT, SWITCH, choices

        with (
            TemporaryDirectory() as tmp,
            patch.object(sys, "platform", "win32"),
            patch.dict(
                os.environ,
                LOCALAPPDATA=str(Path(tmp).resolve()),
                APPLEMUSIC_NO_KEYRING="1",
                APPLEMUSIC_CONFIG_DIR="shared",
            ),
        ):
            folder = isolate_desktop(Path.home())
            self.assertEqual(folder, Path(tmp).resolve() / "AnimeMusicSync/PY02")
            self.assertNotIn("APPLEMUSIC_CONFIG_DIR", os.environ)
            self.assertNotIn("APPLEMUSIC_NO_KEYRING", os.environ)
            self.assertNotIn(LOCAL, choices())
            self.assertTrue({LOGIN, LOGOUT, SWITCH}.issubset(choices()))
            provider = Mock()
            provider.auth.get_config_dir.return_value = (
                folder / ".config/applemusic-mcp"
            )
            with (
                patch.dict(sys.modules, {"applemusic_mcp": provider}),
                patch("animemusicsync.storage.vault.system_backend") as backend,
            ):
                private_provider()
                self.assertEqual(
                    provider.auth._KEYRING_SERVICE, "org.animemusicsync.desktop.mcp"
                )
                provider.auth._keyring.set_keyring.assert_called_once_with(
                    backend.return_value
                )

    def test_no_relative_home(self) -> None:
        import os

        from animemusicsync.apple_music.existing import app_data

        with (
            patch.object(sys, "platform", "win32"),
            patch.dict(os.environ, LOCALAPPDATA="relative"),
            self.assertRaises(Stop),
        ):
            app_data()
