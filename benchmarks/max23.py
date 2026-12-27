"""PYTHONPATH=src:. .venv/bin/python benchmarks/max23.py 4 6 8 8 6 4"""
import json,sys,tempfile
from time import perf_counter
from pathlib import Path
from unittest.mock import Mock
from luna.engine import Engine
from luna.metrics import Trace,current
from luna.qwen35 import PROFILE
from luna.access import Access
from benchmarks.profiles22 import usage

def run(batch):
    with tempfile.TemporaryDirectory() as tmp:
        e=Engine(Path(tmp),model=PROFILE)
        e.batch=batch
        e.access=Access(tmp)
        e.tool_root=tmp
        e.approve=Mock(return_value=False)
        history=[row for i in range(25) for row in [('user',f'Назови число {i}',''),('assistant',str(i),'')]]
        try:
            for i,q in enumerate(('Что такое файл?','Откуда берётся роса?','Откуда берётся роса?',
                                  'Почему лёд плавает?','Поясни последнее','Сколько будет 7+5?','Что ты умеешь?')):
                t=Trace()
                token=current.set(t)
                out=[]
                before=usage(e.process.pid)[0] if e.process else 0
                e.answer(history if i in (3,4) else [],q,[],(1,False,'Авто','',PROFILE,False,False),
                         out.append,Mock(),lambda:False)
                data=t.finish(e.outcome)
                current.reset(token)
                cpu,mem=usage(e.process.pid)
                assert e.model==PROFILE and e.running_threads==4
                print(json.dumps(dict(batch=batch,case=i,calls=t.calls,first=t.ttft,total=data['total'],
                      cpu=cpu-before,pss=mem['Pss_KiB'],swap=mem['SwapTotal_KiB']-mem['SwapFree_KiB'],
                      length=len(''.join(out)),details=data.get('inference'))),flush=True)
        finally:
            e.close()

if __name__=='__main__':
    for n in sys.argv[1:] or ['4']:
        run(int(n))
