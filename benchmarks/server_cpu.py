"""Offline llama.cpp screening, fixed 64 tokens, wall milliseconds, KB."""
from pathlib import Path
import json,time,sys
from luna.engine import Engine
import os,subprocess
from unittest.mock import patch


def launch(command,**kwargs):
    if Path(command[0]).name=='llama-server':
        command=[str(exe),*command[1:],'--device','Vulkan0','-ngl',str(layers),'-lv','4']
        kwargs['stderr']=log
    return popen(command,**kwargs)


popen=subprocess.Popen
if os.getenv('LUNA_BENCH_VK'):
    exe=Path(os.environ['LUNA_BENCH_VK']).resolve(strict=True)
    assert 'Vulkan0: Intel' in subprocess.check_output([str(exe),'--list-devices'],text=True,stderr=subprocess.STDOUT)
    layers=int(os.environ['LUNA_BENCH_LAYERS'])
    assert layers in (2,14,99)
    log=open('layers-'+str(layers)+'.log','w')
    patch('luna.engine.subprocess.Popen',launch).start()


def query(c,prompt):
    start=time.perf_counter()
    first=None
    tokens=0
    with c.stream('POST','/completion',json=dict(prompt=prompt,n_predict=64,ignore_eos=True,
                  temperature=0,seed=13,stream=True,cache_prompt=True)) as res:
        res.raise_for_status()
        for line in res.iter_lines():
            if not line.startswith('data: ') or line.endswith('[DONE]'):
                continue
            data=json.loads(line[6:])
            if data.get('content') and first is None:
                first=time.perf_counter()
            if data.get('timings'):
                times=data['timings']
                tokens=times['predicted_n']
    assert first and tokens==64
    return [round((first-start)*1000,1),round((time.perf_counter()-start)*1000,1),
            round(times['prompt_ms'],1),round(times['predicted_ms'],1)]

for arg in sys.argv[1:] or ['3:4096:3','4:4096:3','6:4096:3','8:4096:3']:
    threads,context,n=map(int,arg.split(':'))
    e=Engine(limit=context)
    e.threads=threads
    try:
        start=time.perf_counter()
        e.start()
        elapsed=time.perf_counter()-start
        pid=e.process.pid
        with e.client() as c:
            props=c.get('/props').raise_for_status().json()
            print('process',pid,e.model,e.running_threads,props['default_generation_settings']['n_ctx'],round(elapsed,3),flush=True)
            for i in range(n+1):
                prompt='Объясни кратко по-русски принцип работы очереди сообщений.' if i%3!=1 else 'Опиши жизненный цикл файла в приложении.'
                began=time.monotonic()
                cpu=Path(f'/proc/{pid}/stat')
                def ticks():
                    return sum(map(int,cpu.read_text().split()[13:15]))
                before=ticks()
                result=query(c,prompt)
                import os
                use=100*(ticks()-before)/os.sysconf('SC_CLK_TCK')/(time.monotonic()-began)
                pss=next(int(l.split()[1]) for l in Path(f'/proc/{pid}/smaps_rollup').read_text().splitlines() if l.startswith('Pss:'))
                print(arg,i,*result,round(use,1),pss,flush=True)
    finally:
        e.close()
