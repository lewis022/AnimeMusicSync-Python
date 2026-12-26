"""Local stdio MCP tools. Credentials stay in this process."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import unicodedata
from urllib.parse import urlsplit

import requests
from mcp.server.fastmcp import FastMCP

BASE = "https://api.music.apple.com"
LISTS = "/v1/me/library/playlists"


class Stop(Exception):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def normal(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def select(song, items):
    choices = {}
    for item in items:
        a = item["attributes"]
        if not all(normal(song[k]) and normal(song[k]) == normal(a[v])
                   for k, v in (("title", "name"), ("artist", "artistName"))):
            continue
        album = a.get("albumName", "")
        if re.search(r"instrumental|karaoke|カラオケ|off vocal|tv[ .-]*(size|ver)|short ver|"
                     r"remix|cover|ライブ|\blive\b|acoustic|伴奏|翻唱", normal(a["name"]+" "+album)):
            continue
        cid = item["id"]
        isrc = a.get("isrc", "")
        duration = a.get("durationInMillis", 0)
        if (not re.fullmatch(r"[0-9]+", cid) or (a.get("playParams") or {}).get("id") != cid
                or not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{3}[0-9]{7}", isrc) or duration < 100000):
            continue
        choices.setdefault((isrc, duration), dict(id=cid, album=album, isrc=isrc, ms=duration))
    if len(choices) == 1:
        return next(iter(choices.values()))
    return {"status": "多版待核" if choices else "未找到可靠匹配"}


class Apple:
    def __init__(self):
        try:
            from applemusic_mcp.server import get_headers
            self.headers = get_headers()
        except Exception:
            raise Stop("请先在本机运行 applemusic-mcp login 完成授权") from None

    def request(self, path, body=None, params=None):
        response = requests.request("GET" if body is None else "POST", BASE + path,
                                    headers=self.headers, json=body, params=params,
                                    allow_redirects=False, timeout=30)
        if response.status_code == 429:
            raise Stop("Apple Music 限流，已停止。请勿连续重试")
        if response.status_code in (401, 403):
            raise Stop("授权或订阅不可用，请检查 applemusic-mcp login")
        expected = 200 if body is None else (201 if path == LISTS else 204)
        if response.status_code != expected:
            raise Stop(f"Apple Music HTTP {response.status_code}，已停止")
        return response.json() if expected != 204 else {}

    def pages(self, path):
        link, seen = path, set()
        while link:
            url = urlsplit(link)
            if url.path != path or url.netloc or url.scheme or link in seen:
                raise Stop("分页地址异常")
            seen.add(link)
            page = self.request(link)
            yield from page["data"]
            link = page.get("next")

    def region(self):
        region, = self.pages("/v1/me/storefront")
        if not re.fullmatch("[a-z]{2}", region["id"]):
            raise Stop("无法确认 Apple Music 地区")
        return region["id"]

    def search(self, region, song):
        time.sleep(0.5)
        result = self.request(f"/v1/catalog/{region}/search", params={
            "term": song["title"]+" "+song["artist"], "types": "songs", "limit": 25})
        return select(song, result["results"].get("songs", {}).get("data", []))

    def snapshot(self, name):
        ids = [x["id"] for x in self.pages(LISTS) if x["attributes"]["name"] == name]
        if len(ids) > 1:
            raise Stop("存在多个同名歌单，请先区分名称")
        if not ids:
            return dict(pid=None, tracks=[])
        pid = ids[0]
        if not re.fullmatch(r"p\.[A-Za-z0-9]+", pid):
            raise Stop("歌单标识异常")
        tracks = []
        for row in self.pages(f"{LISTS}/{pid}/tracks"):
            if row["type"] == "songs":
                cid = row["id"]
            elif row["type"] == "library-songs":
                cid = row["attributes"]["playParams"].get("catalogId")
            else:
                raise Stop("目标含无法核对的曲目")
            if not re.fullmatch("[0-9]+", str(cid)):
                raise Stop("目标含无法核对的目录编号")
            tracks.append(str(cid))
        return dict(pid=pid, tracks=tracks)

    def write(self, name, pid, ids):
        tracks = {"data": [{"id": cid, "type": "songs"} for cid in ids]}
        if pid:
            self.request(f"{LISTS}/{pid}/tracks", tracks)
            return pid
        data = self.request(LISTS, {"attributes": {"name": name}, "relationships": {"tracks": tracks}})
        created, = data["data"]
        return created["id"]


def save(path, data, exclusive=False):
    target = path if exclusive else path.with_suffix(".tmp")
    with target.open("x" if exclusive else "w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    if not exclusive:
        target.replace(path)


class Batch:
    def __init__(self, api, name, home):
        self.api, self.name = api, name
        self.region = api.region()
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.pending = home / (digest(name) + ".json")
        self.plan = None
        self.recovery = None

    def reconcile(self):
        state = json.loads(self.pending.read_text(encoding="utf8"))
        self.recovery = dict(rows=state["rows"], pid=state.get("created") or state["before"]["pid"],
                             region=state["region"])
        if state["region"] != self.region:
            raise Stop("账户地区发生变化，已停止")
        current = self.api.snapshot(self.name)
        expected = state["before"]["tracks"] + state["ids"]
        pid = state.get("created") or state["before"]["pid"]
        if not current["pid"] or (pid and pid != current["pid"]) or current["tracks"] != expected:
            raise Stop("回读与计划不一致，已锁定本次操作。请在 Apple Music 核对，勿重发")
        state.update(after=current, verified=True)
        save(self.pending, state)
        self.pending.rename(self.pending.with_name(f"verified-{time.time_ns()}.json"))
        return dict(rows=state["rows"], pid=current["pid"], verified=True, region=self.region)

    def prepare(self, songs):
        if self.pending.exists():
            return self.reconcile()
        before = self.api.snapshot(self.name)
        seen, ids, rows = set(before["tracks"]), [], []
        for song in songs:
            row = {**song, **self.api.search(self.region, song)}
            if "id" in row:
                cid = row["id"]
                if cid in seen:
                    row["status"] = "已在歌单" if cid in before["tracks"] else "重复匹配"
                else:
                    seen.add(cid)
                    ids.append(cid)
                    row["status"] = "待导入"
            rows.append(row)
        self.plan = dict(name=self.name, region=self.region, before=before, ids=ids, rows=rows)
        return dict(rows=rows, pid=before["pid"], approval=digest(self.plan), region=self.region)

    def commit(self, approval):
        p, self.plan = self.plan, None
        if not p or not p["ids"] or digest(p) != approval:
            raise Stop("清单未获确认")
        if self.api.region() != self.region or self.api.snapshot(self.name) != p["before"]:
            raise Stop("歌单已变化，请重新预览")
        p.update(approval=approval, approved_at=time.time())
        save(self.pending, p, exclusive=True)
        pid = self.api.write(self.name, p["before"]["pid"], p["ids"])
        p.update(created=pid, accepted=True)
        save(self.pending, p)
        return self.reconcile()


def serve(factory=Apple, home=None):
    service = FastMCP("AnimeMusicSync", log_level="ERROR")
    batch = None

    @service.tool()
    def preview(name: str, songs: list[dict]) -> str:
        """Inspect a playlist and match tracks without writing."""
        nonlocal batch
        batch = None
        try:
            batch = Batch(factory(), name, home or Path.home()/".animemusicsync")
            return json.dumps(batch.prepare(songs), ensure_ascii=False)
        except Exception as exc:
            error = str(exc) if isinstance(exc, Stop) else "无法读取 Apple Music，检查授权和网络后再试"
            return json.dumps({"error": error, "recovery": batch.recovery if batch else None})

    @service.tool()
    def commit(approval: str) -> str:
        """Submit the exact approved plan once and read back the full order."""
        try:
            return json.dumps(batch.commit(approval), ensure_ascii=False)
        except Stop as exc:
            return json.dumps({"error": str(exc)})
        except Exception:
            return json.dumps({"error": "写入结果待核对，请勿重复提交"})

    service.run(transport="stdio")


if __name__ == "__main__":
    serve()
