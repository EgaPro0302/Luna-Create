"""Run on the same pair, reverse order each round. Includes Python → Rust copies."""
import time,random
from luna.native_backend import rgba_diff

rng=random.Random(76)
for w,h in ((640,360),(1920,1080),(3840,2160)):
    a=bytes(w*h*4)
    for label,b in [('cursor',a[:-4]+b'blue'),('noise',rng.randbytes(len(a)))]:
        times={'python':[],'rust':[]}
        for i in range(32):
            pair=[]
            for mode in list(times)[::(-1 if i%2 else 1)]:
                then=time.perf_counter()
                result=rgba_diff(a,b,w,h,w*4,mode)
                elapsed=time.perf_counter()-then
                if i>=2:
                    times[mode].append(elapsed*1000)
                pair.append(result)
            assert pair[0]==pair[1]
        print(w,label,*(f'{mode} {sorted(v)[14]:.3f}/{sorted(v)[28]:.3f}' for mode,v in times.items()),flush=True)
