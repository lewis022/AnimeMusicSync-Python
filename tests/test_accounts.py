import sys
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from animemusicsync.apple_music.session import (
    REGION,
    ROOT,
    Accounts,
    Session,
    Stop,
    get_id,
)
from animemusicsync.policy import (
    Action,
    AuthEvent,
    Season,
    State,
    WriteScope,
    next_action,
)
from animemusicsync.storage.vault import SystemVault, system_backend


class Memory:
    value: str | None = None

    def get_password(self, service: str, username: str) -> str | None:
        return self.value

    def set_password(self, service: str, username: str, password: str) -> None:
        self.value = password

    def delete_password(self, service: str, username: str) -> None:
        self.value = None


class AccountTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = Memory()
        self.login = Mock(return_value="synthetic-A")
        self.fetch = Mock(return_value="cn")
        self.accounts = Accounts(SystemVault(self.store), self.login, self.fetch)

    def test_reopen_and_confirmed_expiry(self) -> None:
        self.accounts.check("dev")
        old = self.accounts.vault.read()
        self.assertNotIn("synthetic-A", repr(old))
        reopened = Accounts(SystemVault(self.store), self.login, self.fetch)
        reopened.check("dev")
        self.login.assert_called_once()
        self.assertEqual(reopened.vault.read(), old)
        for event in (AuthEvent.EXPIRED, AuthEvent.REVOKED):
            reopened.end(event)
            self.assertIsNone(reopened.vault.read())
            reopened.check("dev")
            self.assertNotEqual(reopened.vault.read(), old)
        self.assertEqual(self.login.call_count, 3)
        reopened.end(AuthEvent.LOGOUT)
        self.assertIsNone(self.store.value)

    def test_no_developer_no_login(self) -> None:
        with self.assertRaises(Stop):
            self.accounts.check("")
        self.login.assert_not_called()
        self.fetch.assert_not_called()

    def test_switch_resets_scope(self) -> None:
        self.accounts.check("dev")
        a = self.accounts.vault.read()
        self.login.return_value = "synthetic-B"
        self.accounts.check("dev", switch=True)
        b = self.accounts.vault.read()
        assert a and b
        self.assertNotEqual(a.scope, b.scope)

        def scope(s: Session) -> WriteScope:
            return WriteScope(s.scope, Season(2021, 4), "target", ("1",), "one")

        self.assertIs(
            next_action(scope(b), scope(a), State.PREPARED, "cn"), Action.STOP
        )

    def test_wrong_region_keeps_previous(self) -> None:
        self.accounts.check("dev")
        previous = self.store.value
        self.fetch.reset_mock()
        self.fetch.return_value = "jp"
        with self.assertRaises(Stop):
            self.accounts.check("dev", switch=True, folders=True)
        self.assertEqual(self.store.value, previous)
        self.fetch.assert_called_once()

    def test_denial_timeout_rate_limit(self) -> None:
        self.accounts.check("dev")
        previous = self.store.value
        self.accounts.fetch = get_id
        errors = [
            HTTPError("https://example.invalid", n, "", Message(), None)
            for n in (401, 403, 429)
        ]
        for error in [*errors, TimeoutError()]:
            with patch("animemusicsync.apple_music.session.build_opener") as build:
                build.return_value.open.side_effect = error
                with self.assertRaises(Stop):
                    self.accounts.check("dev", folders=True)
                build.return_value.open.assert_called_once()
                self.assertEqual(self.store.value, previous)

    def test_read_only(self) -> None:
        self.fetch.side_effect = ["cn", "root"]
        self.accounts.check("dev", folders=True)
        self.assertEqual([c.args[0] for c in self.fetch.call_args_list], [REGION, ROOT])
        with self.assertRaises(Stop):
            get_id("/v1/me/library/playlists", "dev", "synthetic")

    def test_platform_selection(self) -> None:
        for platform, module, cls in (
            ("win32", "Windows", "WinVaultKeyring"),
            ("darwin", "macOS", "Keyring"),
        ):
            with patch("animemusicsync.storage.vault.import_module") as load:
                self.assertIs(
                    system_backend(platform),
                    getattr(load.return_value, cls).return_value,
                )
                load.assert_called_once_with("keyring.backends." + module)

    def test_no_fallback(self) -> None:
        with patch.object(self.store, "set_password", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                self.accounts.check("dev")
        self.assertIsNone(self.store.value)
