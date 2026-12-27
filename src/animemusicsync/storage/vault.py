"""Use only explicit system backends. No file fallback."""

import json
import sys
from importlib import import_module
from typing import Protocol

from animemusicsync.apple_music.session import Session, Stop

SERVICE = "org.animemusicsync.py02"
KEY = "active"


class Backend(Protocol):
    def get_password(self, service: str, username: str) -> str | None: ...
    def set_password(self, service: str, username: str, password: str) -> None: ...
    def delete_password(self, service: str, username: str) -> None: ...


def system_backend(platform: str) -> Backend:
    if platform not in ("darwin", "win32"):
        raise Stop("此系统暂不支持")
    module = "macOS" if platform == "darwin" else "Windows"
    cls = "Keyring" if platform == "darwin" else "WinVaultKeyring"
    backend: Backend = getattr(import_module("keyring.backends." + module), cls)()
    return backend


class SystemVault:
    def __init__(self, backend: Backend | None = None):
        self.backend = backend if backend is not None else system_backend(sys.platform)

    def read(self) -> Session | None:
        raw = self.backend.get_password(SERVICE, KEY)
        if raw is None:
            return None
        item = json.loads(raw)
        if not all(isinstance(item[k], str) and item[k] for k in ("scope", "token")):
            raise Stop("本地授权无法读取")
        return Session(item["scope"], item["token"])

    def save(self, value: Session) -> None:
        self.backend.set_password(
            SERVICE, KEY, json.dumps({"scope": value.scope, "token": value.token})
        )
        if self.read() != value:
            raise Stop("系统凭据保存未确认")

    def delete(self) -> None:
        if self.backend.get_password(SERVICE, KEY) is not None:
            self.backend.delete_password(SERVICE, KEY)
        if self.backend.get_password(SERVICE, KEY) is not None:
            raise Stop("本地授权清除未确认")
