"""Regression checks for automatic review, all offline."""
import csv
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import source_blind as blind
from source_judge import article, wiki_judge, directory
from source_probe import OLD, OUT, ROOT, read, targets
from source_benchmark import blind_check
from source_pairs import candidate


class ProbeTests(unittest.TestCase):
    def test_overlap(self):
        rows=targets()
        self.assertEqual((len(rows),sum(len(t['groups'])==2 for t in rows)),(100,8))

    def test_wrong_role(self):
        row=dict(title='Jump',artist='Ann',role='ED')
        fact=dict(section='主題歌',title='Jump',credit='「Jump」 Annによるオープニングテーマ。')
        self.assertNotEqual(wiki_judge(row,fact)[0],'用途补证')
        fact['credit']='「Jump」 AnnによるOVAエンディングテーマ。'
        self.assertEqual(wiki_judge(row,fact)[0],'范围冲突')

    def test_work_is_not_a_song(self):
        row=dict(title='Kite',work='Kite',role='ED')
        page=dict(facts=[dict(label='アニメ『Kite』ED「別曲」決定',near=[])])
        self.assertEqual(list(article(row,page)),[])

    def test_versions(self):
        row=dict(title='Song',work='Anime',role='ED',artist='Alice',episodes='official 1')
        item=dict(credit='Alice「Song」',at=3,ep='1',role='ED')
        page=dict(facts=dict(headings=[[1,'『Anime』']],themes=[item]))
        self.assertTrue(list(directory(row,page)))
        item['credit']='Alice「Song (Remix)」'
        self.assertFalse(list(directory(row,page)))
        item.update(credit='Alice「Song」',ep='10')
        self.assertFalse(list(directory(row,page)))

    def test_same_show_only(self):
        a=dict(wid='123',site='a',title='A',role='ED',artist='aa',note='31-')
        b=dict(a,site='b',title='歌',note='#31～')
        self.assertTrue(candidate(a,b))
        self.assertIsNone(candidate(a,dict(b,wid='124')))
        self.assertIsNone(candidate(a,dict(b,role='OP')))

    def test_limit(self):
        with TemporaryDirectory() as tmp, patch.object(blind,'fetch') as request,patch.object(blind.time,'sleep'):
            request.side_effect=HTTPError('https://cal.syoboi.jp',429,'limit',{},None)
            for label in ['first','second']:
                self.assertEqual(blind.retrieve(Path(tmp),label,'https://cal.syoboi.jp',list),[])
            self.assertEqual(request.call_count,1)
            request.side_effect.close()

    def test_publish(self):
        for p in ['2022-summer','2024-winter','2025-winter']:
            old=read(OLD/p/'songs.json')['songs']
            new=read(OUT/p/'songs.json')['songs']
            self.assertEqual([(x['title'],x['artist']) for x in old],[(x['title'],x['artist']) for x in new])
        with (OUT/'open.csv').open(encoding='utf-8-sig') as f:
            self.assertEqual(len(list(csv.reader(f)))-1,28)

    def test_blind(self):
        blind_check('2021-spring')
        report=read(OUT/'2021-spring-check.json')
        self.assertEqual((report['holdout'],report['matched'],report['artist']),(203,160,146))
        self.assertEqual(report['missing_artist_uses'],3)

    def test_no_network_on_replay(self):
        def hashes():
            return {p:sha256(p.read_bytes()).hexdigest() for d in [OUT,blind.OUT/'2021-spring']
                    for p in d.rglob('*') if p.is_file()}
        initial=hashes()
        code="""
import sys,runpy
def stop(event,args):
    if event in ('socket.connect','socket.getaddrinfo'):
        raise RuntimeError('network')
sys.addaudithook(stop)
import source_blind
source_blind.run('2021-spring')
runpy.run_module('source_benchmark',run_name='__main__')
"""
        subprocess.run([sys.executable,'-S','-c',code],cwd=Path(__file__).parent,check=True,stdout=subprocess.DEVNULL)
        self.assertEqual(hashes(),initial)
