"""One disposable test process, one heavy trial. Only sample this process tree."""
import json,os,sys,threading,uuid,signal
from pathlib import Path
from time import monotonic as now,sleep
from luna.config import build_id
from luna.resources import ResourceManager,read

run_id=uuid.uuid4().hex
base=dict(run_id=run_id,build=build_id())
def log(**data):
    print(json.dumps({**base,'at':now(),**data},ensure_ascii=False),flush=True)

def tree(pid):
    yield pid
    for f in Path(f'/proc/{pid}/task').glob('*/children'):
        for child in read(f).split():
            yield from tree(int(child))

def sample(probe):
    load=probe.sample()
    pss=0
    workers=[]
    for pid in set(tree(os.getpid())):
        path=Path(f'/proc/{pid}')
        pss+=sum(int(x.split()[1]) for x in read(path/'smaps_rollup').splitlines() if x.startswith('Pss:'))
        if read(path/'comm')!='llama-server':continue
        for f in (path/'task').glob('*/stat'):
            row=read(f).rsplit(')',1)[-1].split()
            if len(row)>36:
                workers.append([int(f.parent.name),int(row[36]),int(row[11])+int(row[12])])
    log(kind='load',temp=load.cpu_temp,gpu_temp=load.gpu_temp,gpu=load.gpu,cpu=load.cpu,
        mem=load.available,pss_kb=pss,pressure=load.pressure,workers=workers,
        khz=[read(Path(f'/sys/devices/system/cpu/cpu{i}/cpufreq/scaling_cur_freq')) for i in sorted(os.sched_getaffinity(0))],
        psi=read(Path('/proc/pressure/memory')).splitlines()[:1],
        swap=[int(x.split()[1]) for x in read(Path('/proc/vmstat')).splitlines() if x.startswith('pswp')])
    return load

class Guard:
    def __init__(self):
        self.probe=ResourceManager(None)
        self.stop=threading.Event()
        self.end=threading.Event()
    def __enter__(self):
        self.started=now()
        self.probe.sample()
        sleep(.3)
        while True:
            m=sample(self.probe)
            if m.cpu_temp is None or now()-self.started>90:raise SystemExit('guard unavailable')
            if max(m.cpu_temp,m.gpu_temp or 0)<min(75,float(os.getenv('LUNA_LAB_START','75'))) and not m.pressure:break
            sleep(1)
        self.thread=threading.Thread(target=self.monitor,daemon=True)
        self.thread.start()
        return self
    def monitor(self):
        try:
            while not self.end.wait(.3):
                m=sample(self.probe)
                if m.pressure or m.cpu_temp is None or m.cpu_temp>=float(os.getenv('LUNA_LAB_CEILING','85')):break
            else:return
        finally:
            if not self.end.is_set():
                self.stop.set()
                log(kind='abort',reason='pressure or lost monitor')
                for pid in set(tree(os.getpid())):
                    if read(Path(f'/proc/{pid}/comm'))=='llama-server':
                        try:os.kill(pid,signal.SIGTERM)
                        except ProcessLookupError:pass
    def check(self):
        if self.stop.is_set():raise SystemExit(85)
    def __exit__(self,*args):
        self.end.set()
        self.thread.join()
        log(kind='end',duration=now()-self.started,aborted=self.stop.is_set())
        self.check()
