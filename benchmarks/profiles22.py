"""PYTHONPATH=src .venv/bin/python benchmarks/profiles22.py > profiles.jsonl

Serial CPU comparison. Cold = new server, page cache is not flushed.
Use fixed sampling and the same simple question at both token limits.
"""
import json
import os
from pathlib import Path
from time import perf_counter

from luna.config import profiles
from luna.engine import Engine

QUESTION = 'Почему лёд плавает на воде? Ответь кратко по-русски.'


def usage(pid):
    fields = Path(f'/proc/{pid}/stat').read_text().split()
    cpu = sum(map(int,fields[13:15])) / os.sysconf('SC_CLK_TCK')
    values = {}
    for path in (f'/proc/{pid}/smaps_rollup','/proc/meminfo'):
        for line in Path(path).read_text().splitlines():
            key, _, content = line.partition(':')
            if key in ('Rss','Pss','MemAvailable','SwapFree','SwapTotal'):
                values[key+'_KiB'] = int(content.split()[0])
    return cpu, values


def compare(model, title, threads):
    engine = Engine(model=model)
    engine.threads = threads
    try:
        start = perf_counter()
        engine.start()
        pid = engine.process.pid
        startup = perf_counter()-start
        with engine.client() as client:
            for index, limit in enumerate((64,64,128)):
                cpu, _ = usage(pid)
                first = reason = None
                text = ''
                timings = {}
                request = dict(model=model,stream=True,seed=42,temperature=0,max_tokens=limit,
                               messages=[dict(role='user',content=QUESTION)])
                begin = perf_counter()
                with client.stream('POST','/v1/chat/completions',json=request) as response:
                    response.raise_for_status()
                    for line in response.iter_lines():
                        if not line.startswith('data:') or line.endswith('[DONE]'):
                            continue
                        data = json.loads(line[5:])
                        if data.get('timings'):
                            timings = data['timings']
                        for choice in data.get('choices',[]):
                            text += choice.get('delta',{}).get('content') or ''
                            if first is None and text.strip():
                                first = round(perf_counter()-begin,3)
                            reason = choice.get('finish_reason') or reason
                elapsed = perf_counter()-begin
                after, memory = usage(pid)
                print(json.dumps(dict(profile=title,threads=engine.running_threads,requested=threads,
                      context=engine.requested,cold=index==0,startup_s=round(startup,3) if not index else 0,
                      limit=limit,first_s=first,elapsed_s=round(elapsed,3),cpu_s=round(after-cpu,3),
                      finish=reason,text=text,timings=timings,**memory),ensure_ascii=False),flush=True)
    finally:
        engine.close()


if __name__=='__main__':
    for threads in (4,6,8):
        for model,profile in profiles().items():
            if profile.installed:
                compare(model,profile.title,threads)
