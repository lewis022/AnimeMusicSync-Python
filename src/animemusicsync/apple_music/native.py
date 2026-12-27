"""Match one ordinary Mac Music playlist and address tracks only within it."""

import re
import subprocess
import sys
from dataclasses import dataclass

from animemusicsync.export.preview import Recording

from .delivery import Target
from .session import Stop


@dataclass(frozen=True)
class Local:
    playlist: str
    ids: tuple[str, ...]


# No playlist or song name is interpolated into AppleScript.
_SELECT = """
on run argv
    set wanted to item 1 of argv
    tell application "Music"
        set hits to (every user playlist whose name is wanted)
        if (count hits) is not 1 then error "ambiguous"
        set pl to item 1 of hits
        if class of pl is not user playlist or smart of pl then error "unsupported"
        set uid to persistent ID of pl
        set tids to persistent ID of every track of pl
"""
_READ = (
    _SELECT
    + """
        set output to uid
        set trackNamesList to name of every track of pl
        set trackArtistsList to artist of every track of pl
        set trackAlbumsList to album of every track of pl
        set trackLengthsList to duration of every track of pl
        repeat with i from 1 to count tids
            set output to output & linefeed & (item i of tids) & tab & (item i of trackNamesList) & tab & (item i of trackArtistsList) & tab & (item i of trackAlbumsList) & tab & (round ((item i of trackLengthsList) * 1000))
        end repeat
        return output
    end tell
end run
"""
)
_REMOVE = (
    _SELECT
    + """
        if uid is not (item 2 of argv) then error "changed"
        set AppleScript's text item delimiters to ","
        if (tids as text) is not (item 3 of argv) then error "changed"
        set pos to (item 4 of argv) as integer
        set wantedID to item 5 of argv
        if (persistent ID of track pos of pl) is not wantedID then error "changed"
        delete track pos of pl
        return "OK"
    end tell
end run
"""
)


def _run(script: str, *args: str) -> str:
    if sys.platform != "darwin":
        raise Stop("移除和替换目前仅支持 Mac 音乐 App")
    try:
        return subprocess.run(
            ["/usr/bin/osascript", "-e", script, "--", *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=45,
        ).stdout.rstrip("\n")
    except (OSError, subprocess.SubprocessError):
        raise Stop(
            "Mac 音乐 App 未能核实操作，请检查同步及自动化权限，只读核对后再处理"
        ) from None


def match(target: Target, tracks: tuple[Recording, ...]) -> Local:
    rows = _run(_READ, target.name).splitlines()
    mismatch = Stop("Mac 与云端曲序或曲目信息不一致，请等待同步后只读对比")
    if len(rows) != len(tracks) + 1 or not re.fullmatch("[A-F0-9]{16}", rows[0]):
        raise mismatch
    ids = []
    for line, t in zip(rows[1:], tracks, strict=True):
        parts = line.split("\t")
        if (
            len(parts) != 5
            or not re.fullmatch("[A-F0-9]{16}", parts[0])
            or parts[1:4] != [t.name, t.artist, t.album]
            or not parts[4].isdecimal()
            or abs(int(parts[4]) - t.duration) > 1000
        ):
            raise mismatch
        ids.append(parts[0])
    if len(set(ids)) != len(ids):
        raise mismatch
    return Local(rows[0], tuple(ids))


def remove(target: Target, local: Local, pos: int) -> bool:
    if not 1 <= pos <= len(local.ids) or len(local.ids) < 2:
        raise Stop("移除位置无效或将清空歌单")
    return (
        _run(
            _REMOVE,
            target.name,
            local.playlist,
            ",".join(local.ids),
            str(pos),
            local.ids[pos - 1],
        )
        == "OK"
    )
