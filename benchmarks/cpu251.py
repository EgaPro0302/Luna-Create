"""One arm. Use run251.sh for cooling, recovery, isolation and process deadline."""
import os,sys,subprocess
from time import monotonic as now
from pathlib import Path
from unittest.mock import patch
from benchmarks.guard251 import Guard,log
from luna.config import profiles
from luna.engine import Engine

def masks():
    cpus=sorted(os.sched_getaffinity(0))
    cores={}
    for i in cpus:
        path=Path(f'/sys/devices/system/cpu/cpu{i}')
        pair=(path/'topology/thread_siblings_list').read_text().strip()
        cores.setdefault(pair,(i,int((path/'cpufreq/cpuinfo_max_freq').read_text())))
    peak=max(v for i,v in cores.values())
    perf=[i for i,v in cores.values() if v==peak]
    if len(perf)!=4 or len(cores)!=8:raise RuntimeError('Unexpected CPU topology')
    def mask(items):return hex(sum(1<<i for i in items))
    return dict(P=mask(perf),F=mask(i for i,v in cores.values()),A=mask(cpus))

def run(i,arm,n,trial):
    masks_cpu=masks()
    original=subprocess.Popen
    def launch(argv,*args,**kwargs):
        if Path(argv[0]).name=='llama-server':
            argv=[*argv,'--cpu-mask-batch',masks_cpu['A'],'--cpu-strict-batch','0',
                  '--cpu-mask',masks_cpu[arm[0]],'--cpu-strict',str(int(arm[0]!='A'))]
        return original(argv,*args,**kwargs)
    with Guard() as g:
        e=Engine(model=list(profiles())[i])
        e.batch=4
        e.threads=int(arm[1])
        try:
            t=now()
            with patch('subprocess.Popen',launch):e.start(g.stop.is_set)
            proc=Path(f'/proc/{e.process.pid}')
            args=(proc/'cmdline').read_bytes().decode().strip('\0').split('\0')
            flags={k:args[args.index(k)+1] for k in ('-t','-c','-np','-a','--threads-batch','--cpu-mask','--cpu-strict','--cpu-mask-batch','--cpu-strict-batch')}
            lib=sorted({Path(x.split()[-1]).name for x in (proc/'maps').read_text().splitlines() if 'libggml-cpu-' in x})
            log(kind='ready',profile=i,arm=arm,trial=trial,lib=lib,flags=flags,ready=now()-t,proof=getattr(e,'proof',None))
            def cpu():
                a=(proc/'stat').read_text().split()
                return (int(a[13])+int(a[14]))/os.sysconf('SC_CLK_TCK')
            with e.client() as c:
                t=now()
                before=cpu()
                r=c.post('/completion',json=dict(prompt=list(range(200,712)),n_predict=n,ignore_eos=True,
                      temperature=0,seed=42,cache_prompt=False)).raise_for_status().json()
                g.check()
                log(kind='cpu',profile=i,arm=arm,trial=trial,n=n,elapsed=now()-t,cpu_seconds=cpu()-before,
                    ok=r['timings']['predicted_n']==n,**r['timings'])
        finally:e.close()

if __name__=='__main__':run(int(sys.argv[1]),sys.argv[2],int(sys.argv[3]),sys.argv[4])
