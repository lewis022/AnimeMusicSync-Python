"""Pure decisions on already verified facts. No I/O or authorization provider."""

from dataclasses import dataclass
from enum import Enum, auto
from typing import Literal

Month = Literal[1, 4, 7, 10]
Storefront = Literal["cn"]


@dataclass(frozen=True)
class Season:
    year: int
    month: Month

    def __post_init__(self) -> None:
        if type(self.month) is not int or self.month not in (1, 4, 7, 10):
            raise ValueError("请选择 1、4、7 或 10 月")


def storefront(region: str) -> Storefront:
    if region.lower() != "cn":
        raise ValueError("仅支持国区")
    return "cn"


class Format(Enum):
    FULL = 0
    TV_SIZE = 1


class Album(Enum):
    ANIME_COVER = 0
    ARTIST_ALBUM = 1
    ORIGINAL_SINGLE = 2
    VERIFIED_COMPILATION = 3


@dataclass(frozen=True)
class Candidate:
    catalog_id: str
    region: str
    version: Format
    album: Album
    verified_performance: bool
    unresolved_conflict: bool = False


def preferred(candidates: list[Candidate]) -> Candidate | None:
    """For one credited performance only. A title match is insufficient."""
    eligible = (
        c
        for c in candidates
        if c.region.lower() == "cn"
        and c.verified_performance
        and not c.unresolved_conflict
        and c.catalog_id.strip()
    )
    return min(
        eligible,
        key=lambda c: (c.version.value, c.album.value, c.catalog_id),
        default=None,
    )


class AuthEvent(Enum):
    VALID = auto()
    TIMEOUT = auto()
    RATE_LIMIT = auto()
    UNEXPLAINED_DENIAL = auto()
    EXPIRED = auto()
    REVOKED = auto()
    LOGOUT = auto()


def clear_local_auth(event: AuthEvent) -> bool:
    return event in (AuthEvent.EXPIRED, AuthEvent.REVOKED, AuthEvent.LOGOUT)


@dataclass(frozen=True)
class WriteScope:
    account: str
    season: Season
    target: str
    tracks: tuple[str, ...]
    operation_id: str

    def __post_init__(self) -> None:
        if not self.tracks or not all(
            s.strip()
            for s in (self.account, self.target, self.operation_id, *self.tracks)
        ):
            raise ValueError("写入范围不完整")


class State(Enum):
    PREVIEW = auto()
    PREPARED = auto()  # Approval, scope and pre-write snapshot durably recorded
    UNKNOWN = auto()
    NAME_CONFLICT = auto()
    RATE_LIMITED = auto()
    SENT = auto()
    VERIFIED = auto()


class Action(Enum):
    STOP = auto()
    READ_BACK = auto()
    WRITE = auto()


def next_action(
    scope: WriteScope, approved: WriteScope | None, state: State, region: str
) -> Action:
    """Decision only. The caller owns trusted approval, persistence and atomic consumption."""
    if region.lower() != "cn" or approved != scope:
        return Action.STOP
    if state in (State.UNKNOWN, State.NAME_CONFLICT, State.SENT):
        return Action.READ_BACK
    if state is State.PREPARED:
        return Action.WRITE
    return Action.STOP


class SongUse(Enum):
    OPENING = 0
    ENDING = 1
    SPECIAL_ENDING = 2
    INSERT = 3
    OTHER = 4


@dataclass(frozen=True)
class Credit:
    season: Season
    recording_id: str
    work: str
    use: SongUse
    episode: str


def group_credits(credits: list[Credit]) -> dict[tuple[Season, str], list[Credit]]:
    """Only resolved recording identities. Keep every use in its actual season."""
    groups: dict[tuple[Season, str], list[Credit]] = {}
    for credit in credits:
        if not credit.recording_id.strip():
            raise ValueError("录音未确定")
        groups.setdefault((credit.season, credit.recording_id), []).append(credit)
    return groups
