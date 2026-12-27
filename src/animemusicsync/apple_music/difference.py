"""Read-only CN playlist comparison. No update or deletion requests."""

import re
from collections import defaultdict
from dataclasses import dataclass

from animemusicsync.export.preview import Recording
from animemusicsync.matching.recordings import TV, artist, key

from .create import PLAYLISTS
from .delivery import Target, pages, session_id
from .existing import cn_headers
from .readback import _get, snapshot
from .session import Stop


@dataclass(frozen=True)
class Change:
    label: str
    before: int | None
    after: int | None


@dataclass(frozen=True)
class Difference:
    old: tuple[Recording, ...]
    new: tuple[Recording, ...]
    changes: tuple[Change, ...]
    reordered: bool

    @property
    def additions(self) -> tuple[Recording, ...]:
        return tuple(
            self.new[c.after - 1]
            for c in self.changes
            if c.label == "新增" and c.after is not None
        )

    @property
    def append_only(self) -> bool:
        return not self.reordered and all(c.label == "新增" for c in self.changes)


def signature(t: Recording) -> tuple[str, str]:
    return key(TV.sub("", t.name)), artist(t.artist)


def positions(tracks: tuple[Recording, ...]) -> dict[str, int]:
    index = {}
    seen = set()
    for i, t in enumerate(tracks, 1):
        if (
            not re.fullmatch("[0-9]+", t.id)
            or not re.fullmatch("[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", t.isrc)
            or not t.name
            or not t.artist
            or t.duration <= 0
        ):
            raise Stop("缺少有效录音信息，无法可靠对比")
        if t.id in seen or t.isrc in index:
            raise Stop("存在重复曲目或重复录音，停止对比，请先核对")
        index[t.isrc] = i
        seen.add(t.id)
    return index


def compare_recordings(
    old: tuple[Recording, ...], new: tuple[Recording, ...]
) -> Difference:
    if not new:
        raise Stop("新版清单为空，停止对比")
    before = positions(old)
    after = positions(new)
    by_id = {t.id: t.isrc for t in old}
    if any(t.id in by_id and by_id[t.id] != t.isrc for t in new):
        raise Stop("同一目录编号的录音标识不一致，停止对比")
    common = [before[t.isrc] for t in new if t.isrc in before]
    retained = {signature(t) for t in old if t.isrc in after}
    pending: dict[tuple[str, str], list[int]] = defaultdict(list)
    incoming: dict[tuple[str, str], list[int]] = defaultdict(list)
    for t in old:
        if t.isrc not in after:
            pending[signature(t)].append(before[t.isrc])
    for t in new:
        if t.isrc not in before:
            incoming[signature(t)].append(after[t.isrc])
    changes = []
    paired = set()
    for j, t in enumerate(new, 1):
        i = before.get(t.isrc)
        if i is not None:
            prior = old[i - 1]
            if prior.id != t.id:
                changes.append(Change("同录音异版", i, j))
            elif prior != t:
                changes.append(Change("元数据变化", i, j))
            continue
        group = signature(t)
        matches = pending.get(group, [])
        if group in retained or len(incoming[group]) > 1:
            changes.append(Change("多版本待核", None, j))
        elif len(matches) == 1:
            i = matches[0]
            paired.add(i)
            prior = old[i - 1]
            upgrade = (
                TV.search(prior.name)
                and not TV.search(t.name)
                and prior.duration < 120000 <= t.duration
            )
            changes.append(Change("完整版候选" if upgrade else "版本待核", i, j))
        else:
            changes.append(Change("多版本待核" if matches else "新增", None, j))
    for i, t in enumerate(old, 1):
        if t.isrc not in after and i not in paired:
            changes.append(
                Change(
                    "多版本待核" if signature(t) in incoming else "仅原单有", i, None
                )
            )
    return Difference(old, new, tuple(changes), common != sorted(common))


def choices() -> tuple[str, tuple[Target, ...]]:
    h = cn_headers()
    session = session_id(h)
    targets = [
        Target(r["id"], r["attributes"]["name"])
        for r in pages(PLAYLISTS, h)
        if r["type"] == "library-playlists"
    ]
    return session, tuple(sorted(targets, key=lambda t: t.name.casefold()))


def inspect_playlist(
    session: str, target: Target, new: tuple[Recording, ...]
) -> Difference:
    h = cn_headers()
    if session_id(h) != session:
        raise Stop("登录已变化，请重新选择歌单")
    title, ids, _ = snapshot(target.id, lambda path: _get(path, h))
    if title != target.name:
        raise Stop("歌单已改名，请重新选择")
    if len(ids) != len(set(ids)):
        raise Stop("原单含重复曲目，停止对比，请先核对")
    # Revalidate both sides from the CN catalog. Responses can be out of order.
    positions(new)
    requested = list(dict.fromkeys(ids + [t.id for t in new]))
    catalog = {}
    for start in range(0, len(requested), 25):
        batch = requested[start : start + 25]
        rows = _get("/v1/catalog/cn/songs?ids=" + ",".join(batch), h)["data"]
        if not isinstance(rows, list):
            raise Stop("国区目录响应异常")
        for row in rows:
            sid = row["id"]
            if row["type"] != "songs" or sid not in batch or sid in catalog:
                raise Stop("目录编号冲突")
            a = row["attributes"]
            if (a.get("playParams") or {}).get("id") != sid:
                raise Stop("有曲目在国区不可用，无法完整对比")
            catalog[sid] = Recording(
                sid,
                a["name"],
                a["artistName"],
                a["albumName"],
                a["isrc"],
                a["durationInMillis"],
            )
        if any(sid not in catalog for sid in batch):
            raise Stop("目录缺少曲目，请核对后再试")
    if any(catalog[t.id] != t for t in new):
        raise Stop("国区曲目资料有变化，请重新生成预览")
    return compare_recordings(tuple(catalog[sid] for sid in ids), new)
