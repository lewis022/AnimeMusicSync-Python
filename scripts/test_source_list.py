"""Standalone evidence tests. Does not import catalogue or account code."""
import csv
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from source_calendar import parse, elements
from source_collect import FOLDER, atlas, ranking, anishima, fetch, next_period, read
from source_list import OUT, audit, classify, load, overlap, time_match, unique_songs


class Sources(unittest.TestCase):
    def test_hosts(self):
        for url in ("https://example.org", "http://oto-atlas.com/", "https://oto-atlas.com.example.org"):
            with self.assertRaises(ValueError):
                fetch(url)

    def test_http_limit(self):
        with patch("source_collect.build_opener") as build:
            opener = build.return_value
            opener.open.side_effect = HTTPError("https://oto-atlas.com",429,"limit",{},None)
            with self.assertRaises(HTTPError):
                fetch("https://oto-atlas.com")
            opener.open.side_effect.close()
            opener.open.assert_called_once()

    def test_missing_artist(self):
        raw = ('<tr><th scope="rowgroup">A</th><td class="season-role"><span class="theme-tag theme-ed">'
               'ED2</span><small>#3</small></td><td class="season-song">Song</td><td class="season-artist"></td></tr>')
        row, = atlas(raw,"test")
        self.assertEqual((row["sequence"],row["artist"],row["usage_notes"]),(2,"",["#3"]))

    def test_cour_heading(self):
        body = ('<h2><a href="/ja/anime/1/">A</a></h2><p class="mt0 dib">第3クール OP 1</p>'
                '<p>Y</p><p>Z</p><p class="mt0 dib">挿入歌</p><p>Other</p><p>Z</p>')
        hit, = ranking(body)
        self.assertEqual(hit["title"],"Y")

    def test_release_date_removed(self):
        row, = anishima("<h2>A</h2><ul><li>ED：B / C（CV.声）（1月4日配信）</li></ul>","test")
        self.assertEqual(row["artist"],"C（CV.声）")

    def test_calendar(self):
        t, = parse("*オープニングテーマ2「歌」\n:作曲・歌:人\n:使用話数:#2～#7\n")
        self.assertEqual((t["role"],t["artist"],t["note"]),("OP","人","#2～#7"))
        with self.assertRaises(ValueError):
            elements("<Result><Code>400</Code></Result>","TitleItem")

    def test_date_windows(self):
        self.assertTrue(overlap("#1、#3～#6、#9～",[10]))
        self.assertFalse(overlap("#1、#3～#6、#9～",[8]))
        self.assertIsNone(overlap("?",[8]))
        self.assertIsNone(overlap("3",[]))
        self.assertTrue(time_match("2019年度～",[],"2024-winter"))
        self.assertFalse(time_match("2019年度",[],"2024-winter"))
        self.assertEqual(next_period("2024-fall"),"2025-winter")


class FullQuarter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = "2024-winter"
        cls.w,cls.r,cls.u = load(cls.p)
        cls.a,cls.b = classify(cls.p,cls.w,cls.r,cls.u)
        cls.songs = unique_songs(cls.a)

    def test_raw_reconciliation(self):
        for p, counts in [("2024-winter",[128,116,105]),("2025-winter",[140,61,113])]:
            w,r,u = load(p)
            a,b = classify(p,w,r,u)
            self.assertEqual([sum(t["ref"].startswith(p+":"+k+":") for t in r)
                              for k in ["atlas","ranking","anishima"]],counts)
            stats = audit(p,w,r,a,b,unique_songs(a))
            self.assertEqual(stats["raw"],stats["accounted"])
            self.assertFalse([x for x in b if x["site"]=="atlas" and x["reason"].startswith("待核")])
            self.assertGreater(stats["without_charts"],0)
            self.assertEqual(stats["coverage"],"partial")

    def test_first_cour(self):
        self.assertEqual(self.w["153518"]["owner"],"full")
        self.assertIn("運命",[r["title"] for r in self.a if r["wid"]=="153518"])
        self.assertFalse(any(r["wid"]=="154587" for r in self.a))

    def test_late_changes(self):
        self.assertFalse(any(t["title"] in ("Happy≒Future","Wonderful Smile","六号線") for t in self.a))
        self.assertIn("ニタリ",[t["title"] for t in self.a])

    def test_cast_split(self):
        matches = [r for r in self.a if r["title"]=="ああ人生に涙あり"]
        self.assertEqual(len({r["song"] for r in matches}),2)
        self.assertEqual(len({r["artist"] for r in matches}),2)

    def test_uses(self):
        match, = [r for r in self.songs if r["title"]=="Sleep Walking Orchestra"]
        self.assertEqual({t["role"] for t in match["uses"]},{"OP","ED"})

    def test_new_year_no_repeat(self):
        w,r,u=load("2025-winter")
        a,b=classify("2025-winter",w,r,u)
        self.assertFalse(any(x["wid"]=="21" for x in a))
        self.assertIn("Reweave",[x["title"] for x in a if x["wid"]=="163134"])

    def test_lost_evidence_fails(self):
        with self.assertRaises(ValueError):
            audit(self.p,self.w,self.r,self.a,self.b[1:],self.songs)

    def test_no_platform_dependency(self):
        import subprocess
        script = ("import source_list, source_calendar,sys; "
                  "assert not {'check_account','applemusic_mcp','season_catalog','one_song'} & sys.modules.keys()")
        subprocess.run([sys.executable,"-S","-c",script],cwd=Path(__file__).parent,check=True)


class IndependentChecks(unittest.TestCase):
    def test_episode_page(self):
        from source_collect import episode_page
        body = '<h3>第1話ED「A」</h3><p>歌：X</p><h3>第2話ED「B」</h3>'
        self.assertEqual([x["artist"] for x in episode_page(body,"1","test")],["X",""])

    def test_chiba_all_thirteen(self):
        raw = read(FOLDER/"2024-winter"/"episodes-172966.json")
        self.assertEqual([int(r["note"]) for r in raw], list(range(1,14)))
        self.assertEqual(sum(bool(r["artist"]) for r in raw),10)

    def test_source_data_not_mutated(self):
        w,r,u = load("2024-winter")
        before = json.dumps([w,r,u],sort_keys=True)
        classify("2024-winter",w,r,u)
        self.assertEqual(before,json.dumps([w,r,u],sort_keys=True))

    def test_all_exports(self):
        from html.parser import HTMLParser

        class Links(HTMLParser):
            def __init__(self):
                super().__init__()
                self.hrefs = []
                self.rows = 0

            def handle_starttag(self,tag,attrs):
                if tag=="a":
                    self.hrefs.append(dict(attrs)["href"])
                if tag=="tr" and "data-role" in dict(attrs):
                    self.rows += 1

        for period in ("2024-winter","2025-winter"):
            folder = OUT/period
            stats = read(folder/"validation.json")
            with (folder/"season.csv").open(encoding="utf-8-sig",newline="") as src:
                table = list(csv.DictReader(src))
            self.assertEqual(len(table),stats["usage_rows"]+stats["incomplete_credits"])
            self.assertEqual(sum(not t["检索编号"] for t in table), stats["incomplete_credits"])
            parser = Links()
            parser.feed((folder/"index.html").read_text(encoding="utf8"))
            self.assertEqual(parser.rows,stats["usage_rows"])
            for link in parser.hrefs:
                if not link.startswith("https://"):
                    self.assertTrue((folder/link).is_file())

    def test_missing_chart_line_stops(self):
        import source_collect as sc
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp, patch.object(sc,"FOLDER",Path(temp)), patch.object(sc,"fetch") as fetch:
            fetch.return_value = '<span class="theme-tag theme-op">OP</span>'
            with self.assertRaisesRegex(ValueError,"行数"):
                sc.charts("2024-winter")
            self.assertFalse((Path(temp)/"2024-winter/atlas.json").exists())

    def test_cache_only_repeat(self):
        import subprocess
        import hashlib
        def hashes():
            return {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.glob("*/*") if p.is_file()}
        before = hashes()
        code = """import sys
def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):
        raise RuntimeError('unexpected network')
sys.addaudithook(guard)
import source_list,source_accept
for year in ['2024','2025']:
    sys.argv=['source_list',year,'1']
    source_list.main()
    source_accept.validate(year+'-winter')
"""
        subprocess.run([sys.executable,"-S","-c",code],cwd=Path(__file__).parent,check=True,capture_output=True)
        self.assertEqual(before,hashes())

    def test_empty_folder_to_export(self):
        from tempfile import TemporaryDirectory
        from contextlib import ExitStack,redirect_stdout
        import io
        import source_collect as sc
        import source_calendar as cal
        import source_list as sl
        def fixture(url,query=None):
            if "oto-atlas" in url:
                return ('<tr><th scope="rowgroup">A</th><td class="season-role"><span class="theme-tag theme-op">'
                        'OP</span></td><td class="season-song">Song</td><td class="season-artist">Singer</td></tr>')
            if "animemusicranking" in url:
                return '<h2><a href="/ja/anime/1/">A</a></h2><p class="mt0 dib">OP</p><p>Song</p><p>Singer</p>'
            if "anime-song-info" in url:
                return '<h2>A</h2><ul><li>OP：Song / Singer</li></ul>'
            if "cal.syoboi.jp" in url:
                return '<TitleLookupResponse><Result><Code>200</Code></Result><TitleItems/></TitleLookupResponse>'
            if "id_in" in query:
                return {"Page":{"media":[dict(id=10,episodes=12,seasonYear=2024,season="WINTER")]}}
            if "airingSchedules" in query:
                return {"a10":{"pageInfo":{"hasNextPage":False},"airingSchedules":[dict(episode=1,airingAt=1704200000)]}}
            show = dict(id=10,idMal=None,title=dict(native="A"),format="TV",siteUrl="https://anilist.co/anime/10",
                        startDate=dict(year=2024,month=1,day=2),endDate=dict(year=2024,month=3,day=20))
            return {"Page":{"pageInfo":{"hasNextPage":False},"media":[show] if "season:WINTER" in query and "SPECIAL" not in query else []}}
        with TemporaryDirectory() as tmp, ExitStack() as stack, redirect_stdout(io.StringIO()):
            for mod in (sc,cal,sl):
                stack.enter_context(patch.object(mod,"FOLDER",Path(tmp)/"sources"))
            for mod in (sc,cal):
                stack.enter_context(patch.object(mod,"fetch",side_effect=fixture))
            stack.enter_context(patch.object(sl,"OUT",Path(tmp)/"reports"))
            stack.enter_context(patch("time.sleep"))
            stack.enter_context(patch.object(sys,"argv",["source_list","2024","1","--collect"]))
            sl.main()
            exported=read(sl.OUT/"2024-winter"/"songs.json")
            self.assertEqual([s["title"] for s in exported["songs"]],["Song"])
