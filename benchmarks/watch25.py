"""Aggregate only telemetry for this checkout's own server. No user arguments."""
import time,os,json,sys
from pathlib import Path
from luna.resources import ResourceManager,read
probe=ResourceManager(None)
base=Path(sys.argv[1]).resolve()
start=time.monotonic()
while True:
    state=probe.sample()
    v=dict(line.split() for line in read(Path('/proc/vmstat')).splitlines() if line.startswith(('pswpin ','pswpout ')))
    pss=0
    ticks=0
    for proc in Path('/proc').glob('[0-9]*'):
        try:
            if (proc/'exe').resolve(strict=True)!=base/'.runtime/llama-server':continue
            pss+=int(next(s for s in (proc/'smaps_rollup').read_text().splitlines() if s.startswith('Pss:')).split()[1])
            t=(proc/'stat').read_text().split()
            ticks+=int(t[13])+int(t[14])
        except (OSError,ValueError,StopIteration,IndexError):continue
    print(json.dumps(dict(elapsed=round(time.monotonic()-start,1),cpu=state.cpu,temp=state.cpu_temp,
        available=state.available,pss_kb=pss,cpu_seconds=ticks/os.sysconf('SC_CLK_TCK'),swap=v,
        psi=read(Path('/proc/pressure/memory')).splitlines()[0],
        khz=read(Path('/sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq')))),flush=True)
    time.sleep(5)
