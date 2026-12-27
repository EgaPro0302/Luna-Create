"""Measure copies separately. Qt capture and PNG decoding are excluded."""
from luna.native_backend import rgba_diff
import random,time,statistics
r=random.Random(384)
for w,h in ((1280,720),(1920,1080),(3840,2160)):
    a=bytes(w*h*4)
    for case,b in [('same',bytes(len(a))),('cursor',a[:-4]+b'blue'),('noise',r.randbytes(len(a)))]:
        samples={name:[] for name in ('python','rust','copy','copied')}
        for i in range(13):
            values=[]
            for name in list(samples)[::1 if i%2 else -1]:
                start=time.perf_counter()
                if name=='copy':
                    copies=(bytes(memoryview(a)),bytes(memoryview(b)))
                elif name=='copied':
                    values.append(rgba_diff(memoryview(a),memoryview(b),w,h,w*4,'rust'))
                else:
                    values.append(rgba_diff(a,b,w,h,w*4,name))
                if i:samples[name].append((time.perf_counter()-start)*1000)
                if name=='copy':del copies
            assert values[0]==values[1]==values[2]
        print(w,case,*(f'{k} {statistics.median(v):.3f}/{max(v):.3f}' for k,v in samples.items()),flush=True)
