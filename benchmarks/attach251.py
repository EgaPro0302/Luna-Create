"""Only the explicit synthetic fixture harness can start this background loader."""
from threading import Event,Thread
from time import perf_counter
from luna.vision import VisionEngine,selected
from luna.metrics import Trace,current
from benchmarks.guard251 import log

class AttachmentLoad:
    def __init__(self,window):
        self.engine=e=window.engine
        self.paths=tuple(window.paths())
        self.generation=e.access.generation
        self.model=selected(e)
        self.stop=Event()
        self.thread=Thread(target=self.run)
        if not self.paths or e.vision or window.job:raise ValueError('not idle')
        e.attachment_load=self
        self.thread.start()

    def cancel(self):
        self.stop.set()

    def cancelled(self):
        e=self.engine
        return (self.stop.is_set() or e.access.generation!=self.generation or e.access.preset=='deny'
                or selected(e)!=self.model or e.resources.load.pressure)

    def join(self,cancelled):
        while self.thread.is_alive():
            if cancelled():self.cancel()
            self.thread.join(.03)
        if cancelled() or self.cancelled():raise InterruptedError

    def run(self):
        trace=Trace()
        token=current.set(trace)
        state='ready'
        try:
            if self.cancelled():raise InterruptedError
            VisionEngine(self.engine).warmup(self.cancelled)
            if self.cancelled():raise InterruptedError
        except (ValueError,RuntimeError,InterruptedError) as error:
            state=type(error).__name__
            if self.engine.vision:self.engine.vision.close()
            self.engine.vision=None
        finally:
            current.reset(token)
            log(kind='attachment_load',state=state,duration=perf_counter()-trace.start,intervals=trace.intervals)
