"""Standard library only. No requests, player or account."""
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from urllib.error import HTTPError

import source_collect as sc
from source_calendar import swap
from source_list import check_versions, read, FOLDER, save, key
from source_recheck import album_match, CACHE, OUT, WINTERS, wiki_match


class Review(unittest.TestCase):
    def test_stop_on_schedule_limit(self):
        with TemporaryDirectory() as tmp, patch.object(sc,'FOLDER',Path(tmp)), patch.object(sc,'collect_credits') as credits:
            p='2022-summer'
            path=Path(tmp)/p
            save(path/'scope.json',{'pages':dict.fromkeys(['0','1','2','special-review']),'shows':{'1':{}}})
            save(path/'origin.json',{'1':{}})
            with patch.object(sc,'fetch',side_effect=HTTPError('https://graphql.anilist.co',429,'stop',{},None)) as request:
                sc.anilist(p)
                sc.anilist(p)
                self.assertEqual(request.call_count,1)
                self.assertEqual(credits.call_count,2)
                self.assertEqual(read(path/'schedule-stop.json')['status'],429)

    def test_swap_exact(self):
        self.assertEqual(swap('オープニングテーマ「Test」','-#1、#6、#12はオープニングテーマなし、#1、#12はエンディングテーマとして使用'),('Test',{1,12}))

    def test_no_credit_inference(self):
        for line in ['-#12は挿入歌として使用','-#12はエンディングテーマなし','-#12はオープニングテーマなし']:
            self.assertIsNone(swap('オープニングテーマ「Test」',line))

    def test_no_role_inference(self):
        r=dict(title='Hello',role='ED')
        self.assertEqual(wiki_match(r,dict(status=200,url="test",hits=['「Hello」','Aによるオープニングテーマ。']))['kind'],'部分补证')
        self.assertIsNone(wiki_match(r,dict(status=200,url="test",hits=['「Hello Remix」','Aによるエンディングテーマ。'])))

    def test_album(self):
        album=read(CACHE/'album.json')
        rows=read(FOLDER/'2024-winter/episodes-172966.json')
        singers=[album_match(r,album).get('artist') for r in rows]
        self.assertEqual(singers[:10],[None]*10)
        self.assertEqual(len(set(singers[10:])),3)
        self.assertIn('テガちゃん',singers[-1])
        album['tracks'].append(dict(title=rows[-1]['title'],artist='conflict'))
        self.assertNotIn('artist',album_match(rows[-1],album))

    def test_bad_reversal(self):
        raw=[dict(wid='1',title='X',artist='Y',role='OP',site=s,note='') for s in ('a','b')]
        bad=dict(raw[0],site='c',title='Y',artist='X')
        works={'1':dict(owner='normal',aired=[1])}
        self.assertEqual(check_versions(raw+[bad],works)[0],raw)
        self.assertEqual(check_versions(raw[:1]+[bad],works)[1],[])

    def test_split_performers(self):
        raw=[dict(wid='1',title='X',artist=s,role='OP',site='s',note=t)
             for s,t in [('old','1-10'),('current','11-'),('unknown','')]]
        self.assertEqual(check_versions(raw,{'1':dict(owner='normal',aired=[11])})[0],raw[1:])
        self.assertEqual(check_versions(raw,{'1':dict(owner='full',aired=[11])})[0],raw)

    def test_evidence_conservation(self):
        for p in WINTERS:
            d=read(OUT/p/'evidence.json')
            initial=read(FOLDER/p/'single-first.json')
            valid={ref:x for x in d['uses'] for ref in x['refs']}
            omitted={x['ref'] for x in d['exceptions']}
            for item in initial:
                for ref in item.get('refs') or [item['ref']]:
                    self.assertNotEqual(ref in valid,ref in omitted)
            self.assertFalse(any(x['reason']=='待核歌手' for x in d['exceptions']))
            self.assertFalse(any(t['title']=='パズドラマーチ' for t in d['uses']))

    def test_specific_versions(self):
        d=read(OUT/'2025-winter/evidence.json')
        for wid,role in [('171080','ED'),('142842','OP'),('162921','OP'),('182877','OP')]:
            matched=[x for x in d['uses'] if x['wid']==wid and x['role']==role]
            self.assertEqual(len(matched),1)
            self.assertGreater(len(matched[0]['sites']),1)
        self.assertEqual({x['title'] for x in d['uses'] if x['wid']=='235'},{'Shooting star','But ノーラヴ'})
        d=read(OUT/'2024-winter/evidence.json')
        self.assertEqual(len({x['artist'] for x in d['uses'] if x['wid']=='139518' and x['title']=='ああ人生に涙あり'}),2)

    def test_independent_hosts(self):
        from urllib.parse import urlsplit
        for period in (*WINTERS,'2022-summer'):
            data=read(OUT/period/'evidence.json')
            hosts={r['ref']:urlsplit(r['url']).hostname for r in data['records']}
            for x in data['uses']:
                if len(x['sites'])>1:
                    self.assertGreater(len({hosts[k] for k in x['refs']}),1,x['title'])

    def test_cold_quarter(self):
        data=read(OUT/'2022-summer/evidence.json')
        self.assertEqual(data['works']['235']['aired'],list(range(1049,1058)))
        self.assertEqual({x['title'] for x in data['uses'] if x['wid']=='235'},{'SPARKLE','空っぽの心'})
        self.assertFalse({'GRAVITY','halca','麗しき世界','星灯（ひかり）'} & {x['title'] for x in data['uses']})
        self.assertEqual(len([x for x in data['uses'] if x['wid']=='124410']),3)
        self.assertEqual(len([x for x in data['uses'] if x['wid']=='112153' and x['role']=='OP']),1)
        self.assertEqual(len([x for x in data['records'] if x['ref'].startswith('2022-summer:')]),335)

    def test_offline_repeat(self):
        import subprocess, sys, hashlib
        def hashes():
            return {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.rglob('*') if p.is_file()}
        first=hashes()
        code="""
import sys
def guard(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):
        raise RuntimeError('network')
sys.addaudithook(guard)
from source_recheck import run
run()
run(['2022-summer'])
"""
        subprocess.run([sys.executable,'-S','-c',code],cwd=Path(__file__).parent,check=True,capture_output=True)
        self.assertEqual(first,hashes())
