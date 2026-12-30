"""Synthetic comparison rows are accepted only if both arms are comparable."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from benchmarks.report_modes import read,summarize
from luna.qwen35 import MODEL


class Reports(TestCase):
    def setUp(self):
        folder=TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/'log'
        self.rows=[
            dict(kind='ready',model=MODEL.sha,profile='max',arm='0',threads=4,ctx=8192),
            dict(kind='begin',case='capital'),
            dict(kind='load',pressure=False,pss_kb=1048576,cpu=20,temp=65),
            dict(kind='result',profile='max',arm='0',case='capital',same_pid=True,output='Лиссабон',stop='stop',
                 exact=True,first=.6,elapsed=1.2,cpu_s=3.5,pauses=0,reasoning_chunks=0,
                 usage=dict(prompt_tokens=123),timings=dict(predicted_ms=500,predicted_n=6)),
            dict(kind='end',aborted=False),
        ]

    def results(self):
        self.path.write_text(''.join(json.dumps(dict(at=t,build='abcd',run_id='123',**r))+'\n'
                                     for t,r in enumerate(self.rows)))
        return list(read(self.path))

    def test_time_weighting_and_truncated_attempts(self):
        rows=self.results()
        info=summarize(rows)[0]
        self.assertEqual(info['peak_pss_mib'],1024)
        self.assertEqual(info['decode_tps'],10)
        self.assertEqual(info['correct'],1)
        self.rows[3]['stop']='length'
        limited=summarize(self.results())[0]
        self.assertEqual((limited['correct'],limited['truncated'],limited['n']),(0,1,1))
        with self.assertRaises(ValueError):
            summarize(rows+rows)
        with self.assertRaises(ValueError):
            summarize(rows+[dict(rows[0],arm='192',case='rank')])

    def test_reject_unverified_runs(self):
        for index,key,value in ((0,'model','other'),(3,'same_pid',False),(3,'reasoning_chunks',2),
                                (4,'aborted',True),(2,'pressure',True),(3,'exact',False)):
            before=deepcopy(self.rows)
            self.rows[index][key]=value
            with self.assertRaises(ValueError):
                self.results()
            self.rows=before
