"""Offline diagnostic only. No UI, downloads or draft-text logging.
Use run251.sh after CPU qualification, once with A, once with B, then BA.
"""
from pathlib import Path
from unittest.mock import patch
import os,subprocess,sys
from time import perf_counter as clock
from luna import qwen35 as q
from luna.config import RUNTIME,ROOT
from luna.context import build
from luna.engine import Engine
from luna.resources import memory,GIB
from luna.file_tools import stamp
from benchmarks.guard251 import Guard,log

NAME='mtp-Qwen3.5-4B-Q4_0.gguf'
HEAD=q.Component(NAME,ROOT/'offline'/NAME,436417984,
    'ed8be990c89a87df4bfa09201707802fb0a59308ce10cda664a820ee352e71df')

def main(arm):
    help_text=subprocess.check_output([RUNTIME/'llama-server','--help'],text=True,stderr=subprocess.STDOUT)
    options=all(t in help_text for t in ('draft-mtp','--spec-draft-model','--spec-draft-n-max'))
    installed=HEAD.path.is_file() and not HEAD.path.is_symlink()
    log(kind='mtp_preflight',revision=q.REVISION,installed=installed,help_flags=options,
        target=q.MODEL.sha,draft=HEAD.sha,size=HEAD.size)
    if not installed or not options or arm=='check':return
    if arm not in ('A','B') or memory()['MemAvailable']<8*GIB:raise SystemExit('memory or arm')
    with Guard() as g,HEAD.path.open('rb') as head:
        rev=stamp(os.fstat(head.fileno()))
        HEAD.verify(g.stop.is_set,expected=rev)
        if stamp(HEAD.path.stat())!=rev:raise ValueError('head changed')
        original=subprocess.Popen
        def launch(argv,**kw):
            if arm=='B' and Path(argv[0]).name=='llama-server':
                kw['pass_fds']=(*kw['pass_fds'],head.fileno())
                argv=[*argv,'--spec-type','draft-mtp','--spec-draft-model',f'/proc/self/fd/{head.fileno()}',
                      '--spec-draft-n-max','3']
            return original(argv,**kw)
        e=Engine(model=q.PROFILE)
        try:
            with patch('subprocess.Popen',launch):e.start(g.stop.is_set)
            if not e.proof['confirmed'] or stamp(HEAD.path.stat())!=rev:raise ValueError('unverified')
            with e.client() as c:
                msgs,*_=build(c,8192,[],'Объясни по-русски, как вода превращается в лёд.',[],[],g.stop.is_set)
                t=clock()
                r=c.post('/v1/chat/completions',json=dict(model=e.model,messages=msgs,temperature=.25,
                    seed=42,max_tokens=512)).raise_for_status().json()
                elapsed=clock()-t
                g.check()
                m=r['timings']
                log(kind='mtp',arm=arm,proof=e.proof,elapsed=elapsed,confirmed_tokens=m['predicted_n'],
                    end_to_end=m['predicted_n']/elapsed,proposed=m.get('draft_n'),accepted=m.get('draft_n_accepted'),
                    verification_steps=m.get('verification_steps'),qualified=False)
        finally:e.close()

if __name__=='__main__':main(sys.argv[1] if len(sys.argv)>1 else 'check')
