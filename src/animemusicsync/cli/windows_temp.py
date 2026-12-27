"""Check the current process's temp directories before Tk, Chrome or exports start."""

import os
import tempfile
from pathlib import Path


def writable(folder: Path) -> bool:
    if not folder.is_absolute():
        return False
    try:
        with tempfile.TemporaryDirectory(dir=folder, prefix="ams-") as probe:
            (Path(probe) / "check").write_bytes(b"ok")
        return True
    except (ValueError, OSError):
        return False


def configure_temp(local: Path) -> Path:
    fallback = local / "AnimeMusicSync" / "Temp"
    checked: dict[Path, bool] = {}
    for key in ("TMP", "TEMP", "TMPDIR"):
        value = os.environ.get(key)
        if value:
            path = Path(value)
            if path not in checked:
                checked[path] = writable(path)
    if (
        checked
        and all(checked.values())
        and os.environ.get("TEMP")
        and os.environ.get("TMP")
    ):
        return Path(os.environ["TMP"])
    safe = next((p for p, ok in checked.items() if ok), None)
    if safe is None:
        if not local.is_absolute() or fallback.resolve() != fallback:
            raise OSError("Invalid application directory")
        fallback.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not writable(fallback):
            raise OSError("No writable temporary directory")
        safe = fallback
    for key in ("TMP", "TEMP", "TMPDIR"):
        os.environ[key] = str(safe)
    tempfile.tempdir = None
    return safe
