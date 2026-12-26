"""60 s samples. Offscreen. No model, portal, desktop or audio."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,process_time,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
def pump(duration):
    start=last=monotonic()
    cpu=process_time()
    gap=0
    while monotonic()-start<duration:
        app.processEvents()
        now=monotonic()
        gap=max(gap,now-last)
        last=now
        sleep(.008)
    return round(100*(process_time()-cpu)/(monotonic()-start),3),round(gap*1000,1)

with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w=Window(Path(tmp))
    try:
        w.show()
        pump(6)
        for mode in ('normal','minimized','reduced'):
            if mode=='minimized':
                w.showMinimized()
            elif mode=='reduced':
                w.showNormal()
                w.effects['reduce']=True
                w.activity('idle')
            pump(1)
            for i in range(2):
                print(mode,i,pump(60),flush=True)
    finally:
        w.close()
