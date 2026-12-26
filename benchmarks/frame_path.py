"""Decoded capture pair → exact bounding box and payload. No personal pixels."""
import io,json,os,resource,sys,tempfile,time
from PySide6.QtGui import QImage
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.screen_detail import png,crop
from luna.vision import changes,encode

def packet(manager,data):
    stamp=time.monotonic()
    raw=json.dumps(dict(size=len(data),sampled=stamp)).encode()+b'\n'+data
    try:
        manager._read(io.BytesIO(raw),manager.stop_event,None)
    except RuntimeError as exc:
        if 'завершён' not in str(exc):
            raise
    return manager.frames[-1][1]

def bench(func,n):
    func()
    cpu=time.process_time()
    samples=[]
    for _ in range(n):
        start=time.perf_counter()
        func()
        samples.append((time.perf_counter()-start)*1000)
    samples.sort()
    return [round(samples[i],3) for i in (n//2-1,(95*n+99)//100-1)]+[round((time.process_time()-cpu)*1000/n,3)]

with tempfile.TemporaryDirectory() as tmp:
    m=ScreenCaptureManager(Access(tmp))
    for width in (1280,1920,3840):
        h=width*9//16
        image=QImage(width,h,QImage.Format_RGBA8888)
        image.fill('white')
        first=png(image)
        image.setPixelColor(width-1,h-1,'blue')
        last=png(image)
        a,b=packet(m,first),packet(m,last)
        def pair():
            assert changes(a,b)==(width-1,h-1,width,h,1)
        def pipeline():
            x,y=packet(m,first),packet(m,last)
            assert changes(x,y)==(width-1,h-1,width,h,1)
            encode(x,768)
            encode(y,768)
        print(width,'PNG',len(first)+len(last),'pair',bench(pair,30),'pipeline',bench(pipeline,30),
              'peak KiB',resource.getrusage(0).ru_maxrss,flush=True)
    m.stop(shutdown=True)
