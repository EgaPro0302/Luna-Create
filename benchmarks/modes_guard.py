"""Extra thermal headroom for repeated synthetic CPU trials on Linux."""
import os
import signal
import threading
from time import monotonic as now,sleep
from benchmarks.guard251 import log
from luna.resources import ResourceManager


def limits():
    for key,n in [('LUNA_LAB_START',58),('LUNA_LAB_CEILING',85)]:
        os.environ[key]=str(min(float(os.getenv(key,str(n))),n))


def recover(g):
    start=now()
    sensor=ResourceManager(None)
    while True:
        g.check()
        m=sensor.sample()
        if m.cpu_temp is None or now()-start>90:
            raise SystemExit('No recovery')
        if not m.pressure and now()-start>=16 and m.cpu_temp<59 and (m.gpu_temp or 0)<75:
            log(kind='recovery',delay=now()-start,temp=m.cpu_temp)
            return
        sleep(.6)


class Cooler:
    """Pause only the owned benchmark server. Guard still enforces hard limits."""
    def __init__(self,proc,guard):
        self.proc=proc
        self.g=guard
        self.end=threading.Event()
        self.thread=threading.Thread(target=self.watch,daemon=True)
        self.pauses=0

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self,*args):
        self.end.set()
        self.thread.join()

    def watch(self):
        sensor=ResourceManager(None)
        while not self.end.wait(.17) and not self.g.stop.is_set() and self.proc.poll() is None:
            m=sensor.sample()
            if m.cpu_temp and m.cpu_temp>=78:
                start=now()
                self.pauses+=1
                log(kind='soft_pause',temp=m.cpu_temp,count=self.pauses)
                try:
                    self.proc.send_signal(signal.SIGSTOP)
                    while not self.end.wait(.25) and not self.g.stop.is_set():
                        if self.proc.poll() is not None:
                            return
                        m=sensor.sample()
                        if m.cpu_temp is None or now()-start>88:
                            self.proc.kill()
                            self.g.stop.set()
                            return
                        if m.cpu_temp<63 and not m.pressure and now()-start>=4:
                            break
                finally:
                    self.proc.send_signal(signal.SIGCONT)
                    log(kind='resume',delay=now()-start)
