"""Isolated prefill experiment. No answer-quality inference from this probe."""
import json
from time import perf_counter
from luna.engine import Engine
from luna.qwen35 import PROFILE
from luna.context import build,relevant_pairs
from benchmarks.profiles22 import usage

for iteration,batch in enumerate((4,6,8,8,6,4)):
    e=Engine(model=PROFILE)
    e.batch=batch
    try:
        start=perf_counter()
        e.start()
        startup=perf_counter()-start
        with e.client() as c:
            for i,q in enumerate(('Что такое файл?','Откуда берётся роса?','Откуда берётся роса?')):
                before,_=usage(e.process.pid)
                start=perf_counter()
                messages,n,_=build(c,e.limit,[],q,[],[],lambda:False)
                data=c.post('/v1/chat/completions',json=dict(model=PROFILE,messages=messages,
                       max_tokens=1,temperature=0)).raise_for_status().json()
                elapsed=perf_counter()-start
                after,mem=usage(e.process.pid)
                print(json.dumps(dict(batch=batch,case=i,elapsed=elapsed,template=n,
                    startup=startup if not i else None,cpu=after-before,pss=mem['Pss_KiB'],
                    swap=mem['SwapTotal_KiB']-mem['SwapFree_KiB'],timings=data.get('timings'))),flush=True)
            if batch==4:
                h=[row for j in range(25) for row in [("user",f"Назови число {j}",""),("assistant",str(j),"")]]
                for case,q in enumerate(("Почему лёд плавает?","Поясни последнее"),3):
                    for variant in (("A","B") if not iteration else ("B","A")):
                        messages,n,_=build(c,e.limit,h if variant=="A" else relevant_pairs(h,q),q,[],[],lambda:False)
                        result=c.post("/v1/chat/completions",json=dict(model=PROFILE,messages=messages,max_tokens=1,temperature=0)).raise_for_status().json()
                        print(json.dumps(dict(case=case,variant=variant,template=n,timings=result.get("timings"))),flush=True)
    finally:
        e.close()
