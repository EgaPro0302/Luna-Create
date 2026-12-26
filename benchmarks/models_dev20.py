"""Small fixed-work CPU comparison using installed models only."""
from pathlib import Path
from time import perf_counter
import json
from luna.config import profiles
from luna.engine import Engine

for name,profile in profiles().items():
    if not profile.installed:
        continue
    e = Engine(limit=4096,model=name)
    try:
        start = perf_counter()
        e.start()
        print(profile.title,'startup',round(perf_counter()-start,3),flush=True)
        with e.client() as c:
            for n in (64,128):
                for i in range(2):
                    start = perf_counter()
                    first = None
                    count = 0
                    request = dict(model=name,stream=True,temperature=0,seed=13,max_tokens=n,
                                   messages=[dict(role='user',content='Объясни по-русски, почему зимой день короче. Приведи пример для Москвы.')])
                    with c.stream('POST','/v1/chat/completions',json=request) as r:
                        r.raise_for_status()
                        for line in r.iter_lines():
                            if not line.startswith('data: ') or line.endswith('[DONE]'):
                                continue
                            data = json.loads(line[6:])
                            if data.get('timings'):
                                times = data['timings']
                                count = times['predicted_n']
                            if data.get('choices'):
                                choice = data['choices'][0]
                                if choice.get('delta',{}).get('content') and not first:
                                    first = perf_counter()-start
                    rss = next(line for line in Path(f'/proc/{e.process.pid}/status').read_text().splitlines() if line.startswith('VmRSS'))
                    print(profile.title,n,i,round(first or 0,3),round(perf_counter()-start,3),count,
                          round(times['predicted_per_second'],2) if count else None,choice['finish_reason'],rss,flush=True)
    finally:
        e.close()
