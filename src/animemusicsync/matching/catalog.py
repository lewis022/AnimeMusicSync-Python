"""CN song metadata. Persist one result per transaction, including empty hits."""

import json
import re
import sqlite3
import time
from collections.abc import Callable
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from animemusicsync.apple_music.session import NoRedirect, Stop
from animemusicsync.sources.compare import compare
from animemusicsync.sources.freeze import digest
from animemusicsync.sources.season import Row, encode, norm


def inputs(folder: Path) -> list[Row]:
    data = json.loads((folder / "review.json").read_bytes())
    comparisons = json.loads((folder / "comparison.json").read_bytes())
    summary = json.loads((folder / "summary.json").read_bytes())
    holdout = [x["input"] for x in comparisons]
    if (
        data["period"] != summary["period"]
        or digest(encode(holdout)) != summary["holdout_sha256"]
        or len(data["candidates"]) != summary["review"]["usages"]
    ):
        raise ValueError("季度、用途数量或对照来源有变化")
    current = compare(data, holdout)
    for x, y in zip(comparisons, current, strict=True):
        other = [
            j
            for j, c in enumerate(data["candidates"])
            if norm(c["title"]) == norm(y["title"]) and j not in y["usage"]
        ]
        if (x["review_signed"], x["review_indices"], x["other_title_indices"]) != (
            y["signed"],
            y["usage"],
            other,
        ):
            raise ValueError("对照行与用途不一致，请重新生成来源报告")
    flags = {
        i
        for x in comparisons
        if not x["review_signed"]
        for i in x["review_indices"] + x["other_title_indices"]
    }
    result = []
    for i, c in enumerate(data["candidates"]):
        tid = data["works"][c["wid"]].get("tid")
        mismatch = tid and any(
            m["source"] == "calendar" and m["ref"].split(":")[0] != str(tid)
            for m in c["rows"]
        )
        reason = "来源作品编号不符" if mismatch else "对照差异" if i in flags else ""
        term = f"{c['title']} {c['artist']}".strip()
        result.append(
            dict(
                line=i + 1,
                wid=c["wid"],
                episodes=c["episodes"],
                references=[m["url"] for m in c["rows"]],
                work=c["work"],
                role=c["role"],
                title=c["title"],
                artist=c["artist"],
                term=term,
                blocked=reason,
                album_evidence=[
                    f
                    for f in c.get("album_evidence", [])
                    if f["kind"] in ("cover_evidence", "compilation_evidence")
                    and f["url"].startswith("https://")
                ],
                unreleased_evidence=c.get("unreleased_evidence"),
            )
        )
    return result


def parse(doc: Row) -> list[Row]:
    results = doc["results"]
    if not isinstance(results, dict) or "errors" in doc:
        raise ValueError
    songs = results.get("songs", {"data": []})["data"]
    if not isinstance(songs, list):
        raise ValueError
    rows = []
    for s in songs:
        a = s["attributes"]
        if (
            s["type"] != "songs"
            or not s["id"].isdigit()
            or any(not isinstance(a.get(k), str) for k in ("name", "artistName"))
            or any(
                a.get(k) is not None and not isinstance(a[k], str)
                for k in ("albumName", "isrc", "url")
            )
        ):
            raise ValueError
        rows.append(
            dict(
                id=s["id"],
                playable=(a.get("playParams") or {}).get("id") == s["id"],
                **{
                    k: a.get(k)
                    for k in (
                        "name",
                        "artistName",
                        "albumName",
                        "isrc",
                        "durationInMillis",
                        "releaseDate",
                        "url",
                    )
                },
            )
        )
    return rows


def search(term: str, headers: dict[str, str]) -> list[Row]:
    query = urlencode(dict(types="songs", term=term, limit=25))
    return parse(request("search?" + query, headers))


def credits(batch: str, headers: dict[str, str]) -> list[Row]:
    if batch.startswith("artist:"):
        query = urlencode(dict(types="artists", term=batch[7:], limit=5))
        doc = request("search?" + query, headers)
        hits = doc["results"].get("artists", {"data": []})["data"]
        return [
            dict(id=h["id"], name=h["attributes"]["name"])
            for h in hits
            if h["type"] == "artists" and h["id"].isdigit()
        ]
    if not re.fullmatch(r"songs:[0-9]+(,[0-9]+){0,19}", batch):
        raise ValueError
    ids = batch[6:]
    rows = []
    for item in request("songs?ids=" + ids + "&include=artists", headers)["data"]:
        if item["type"] != "songs" or item["id"] not in ids.split(","):
            raise ValueError
        artists = item["relationships"]["artists"]["data"]
        if len(artists) == 1 and artists[0]["type"] == "artists":
            rows.append(
                dict(
                    id=item["id"],
                    artist_id=artists[0]["id"],
                    name=item["attributes"]["artistName"],
                )
            )
    return rows


def albums(batch: str, headers: dict[str, str]) -> list[Row]:
    if not re.fullmatch(r"albums:[0-9]+(,[0-9]+){0,19}", batch):
        raise ValueError
    ids = batch.split(":")[1]
    doc = request("albums?ids=" + ids, headers)
    rows = []
    for item in doc["data"]:
        if item["type"] != "albums" or item["id"] not in ids.split(","):
            raise ValueError
        a = item["attributes"]
        rows.append(
            dict(
                id=item["id"],
                artist=a["artistName"],
                name=a["name"],
                single=a.get("isSingle"),
                compilation=a.get("isCompilation"),
                date=a.get("releaseDate"),
            )
        )
    return rows


def request(path: str, headers: dict[str, str]) -> Row:
    if not path.startswith(("search?", "albums?ids=", "songs?ids=")):
        raise ValueError
    auth = {
        k: v
        for k, v in headers.items()
        if k.lower() in ("authorization", "origin", "referer", "user-agent")
    }
    req = Request("https://api.music.apple.com/v1/catalog/cn/" + path, headers=auth)
    try:
        with build_opener(NoRedirect()).open(req, timeout=15) as response:
            doc: Row = json.load(response)
            if isinstance(doc, dict) and any(
                str(e.get("status")) == "429" for e in doc.get("errors", [])
            ):
                raise Stop("限流 429，停止访问")
            if not isinstance(doc, dict) or "errors" in doc:
                raise ValueError
            return doc
    except HTTPError as e:
        e.close()
        if e.code == 429:
            raise Stop("限流 429，停止访问") from None
        if e.code < 500:
            raise Stop(f"国区检索停止 HTTP {e.code}") from None
        raise OSError from None


def cache(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.execute(
        "create table if not exists cn(term text primary key, songs text, status text, seconds real, attempts integer)"
    )
    return db


def saved(db: sqlite3.Connection) -> dict[str, list[Row]]:
    return {
        term: json.loads(raw)
        for term, raw in db.execute("select term,songs from cn where status='ok'")
    }


def collect(
    db: sqlite3.Connection,
    terms: list[str],
    fetch: Callable[[str], list[Row]],
    delay: float = 1.2,
) -> None:
    for term in terms:
        total = 0.0
        for attempt in (1, 2):
            time.sleep(delay)
            start = time.monotonic()
            songs = []
            status = "ok"
            try:
                songs = fetch(term)
            except Stop as e:
                status = str(e)
            except (
                OSError,
                HTTPException,
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                AttributeError,
            ):
                status = "读取失败"
            total += time.monotonic() - start
            with db:
                db.execute(
                    "insert or replace into cn values (?,?,?,?,?)",
                    (
                        term,
                        json.dumps(songs, ensure_ascii=False),
                        status,
                        total,
                        attempt,
                    ),
                )
            if status == "ok":
                break
            if status != "读取失败":
                raise Stop(status)


def fill_albums(
    db: sqlite3.Connection, pending: list[str], headers: dict[str, str]
) -> None:
    """Re-use validated album IDs even if adding a track shifts batch boundaries."""
    known = {
        a["id"]: a
        for k, rows in saved(db).items()
        if k.startswith("albums:")
        for a in rows
    }

    def missing(key: str) -> list[str]:
        return [i for i in key[7:].split(",") if i not in known]

    def fetch(key: str) -> list[Row]:
        remaining = missing(key)
        hits = albums("albums:" + ",".join(remaining), headers) if remaining else []
        index = {**known, **{x["id"]: x for x in hits}}
        return [index[i] for i in key[7:].split(",") if i in index]

    for key in pending:
        if missing(key):
            collect(db, [key], fetch)
        else:
            with db:
                db.execute(
                    "INSERT OR IGNORE INTO cn VALUES (?,?,'ok',0,0)",
                    (key, json.dumps(fetch(key), ensure_ascii=False)),
                )
