"""Private, cancellable UDS transport for a single Job. No shared HTTP pool."""
import logging,re,socket,threading,time
import httpcore,httpx
from . import binding
from .metrics import current

class Slots:
    """Keep only numeric slot events. No raw lines leave the reader."""
    def __init__(self,pipe):
        self.task=-1
        self.released=-1
        self.assigned=self.prefill=self.free=None
        threading.Thread(target=self.read,args=(pipe,),daemon=True).start()

    def read(self,pipe):
        with pipe:
            for line in pipe:
                if b'| task ' not in line:continue
                match=re.search(rb'id +0 \| task +(\d+) \| (.*)',line)
                if not match:continue
                task,body=int(match[1]),match[2]
                if body.startswith(b'processing task'):
                    self.assigned=time.perf_counter()
                    self.prefill=None
                    self.task=task
                elif b'prompt processing progress' in body and task==self.task and self.prefill is None:
                    self.prefill=time.perf_counter()
                elif body.startswith(b'stop processing'):
                    self.free=time.perf_counter()
                    self.released=task

class Request:
    def __init__(self,engine,cancelled):
        self.engine=engine
        self.cancelled=cancelled
        self.stopped=threading.Event()
        self.socket=None
        self.sent=False
        self.generating=False
        self.pending_ids=None
        self.before=-1
        self.trace=current.get()

    def check(self):
        if self.stopped.is_set() or self.cancelled():raise InterruptedError

    def stop(self):
        self.stopped.set()
        stream=self.socket
        if stream is None and self.engine.active is self:
            stream=self.engine.stream_socket
        if stream is not None:
            try:stream.shutdown(socket.SHUT_RDWR)
            except OSError:pass

    def prepare(self,request):
        self.check()
        self.generating=request.url.path in ('/completion','/v1/chat/completions')
        if self.generating:
            binding.check(self.engine)
            self.before=self.engine.slots.task if self.engine.slots else -1
            self.sent=False

    def mark(self,event):
        if self.generating and self.trace:self.trace.event(event)

    def settle(self):
        e=self.engine
        slots=e.slots
        if not slots or not self.sent:return
        trace=self.trace
        interrupted=self.stopped.is_set() or self.cancelled()
        if interrupted:
            # An idle snapshot alone can precede dispatch. Require the matching
            # launch + release from our single slot, followed by an idle probe.
            end=time.monotonic()+12
            with e.client() as c:
                while time.monotonic()<end and e.process.poll() is None:
                    if slots.task>self.before and slots.released==slots.task:
                        try:
                            rows=c.get('/slots',timeout=.4).raise_for_status().json()
                            if len(rows)==1 and rows[0]['is_processing'] is False:
                                if trace:trace.event('idle_confirmed')
                                break
                        except (httpx.HTTPError,ValueError,TypeError,KeyError):pass
                    time.sleep(.025)
                else:
                    logging.warning('cancel: slot release unconfirmed, stopping owned server')
                    if trace:trace.event('slot_watchdog')
                    e.stop()
        if trace and trace.inference and slots.task>self.before:
            row=trace.inference[-1]
            row['slot_task']=slots.task
            for key,at in [('slot_assigned',slots.assigned),('prefill_progress',slots.prefill),
                           ('slot_free',slots.free if slots.released==slots.task else None)]:
                if at is not None and at>=trace.start:row[key]=at-trace.start

class Stream(httpcore.NetworkStream):
    def __init__(self,stream,owner):
        self.stream,self.owner=stream,owner
    def read(self,max_bytes,timeout=None):
        self.owner.check()
        return self.stream.read(max_bytes,timeout)
    def write(self,buffer,timeout=None):
        self.owner.check()
        body=bool(buffer and self.owner.generating and not buffer.startswith(b'POST '))
        if body:
            self.owner.sent=True
            self.owner.engine.last_ids=()
        self.stream.write(buffer,timeout)
        if body and self.owner.pending_ids is not None:
            self.owner.engine.last_ids=self.owner.pending_ids
            self.owner.pending_ids=None
        if buffer:
            self.owner.mark('send')

    def close(self):
        self.stream.close()
        self.owner.socket=None
    def get_extra_info(self,info):
        return self.stream.get_extra_info(info)

class Backend(httpcore.SyncBackend):
    def __init__(self,owner):
        self.owner=owner
    def connect_unix_socket(self,*args,**kwargs):
        self.owner.check()
        stream=super().connect_unix_socket(*args,**kwargs)
        try:
            sock=stream.get_extra_info('socket')
            e=self.owner.engine
            if e.process is not None:binding.peer(sock,e.process.pid)
            self.owner.socket=e.stream_socket=sock
            self.owner.check()
            self.owner.mark('connected')
            return Stream(stream,self.owner)
        except BaseException:
            stream.close()
            raise

class Transport(httpx.HTTPTransport):
    # Version-bound adapter: requirements pins httpx 0.29 / httpcore 1.0.
    # No trace callback required. New connection for every operation.
    def __init__(self,owner):
        self.owner=owner
        self._pool=httpcore.ConnectionPool(uds=owner.engine.sock,network_backend=Backend(owner),
                                           max_connections=1,max_keepalive_connections=0)
    def handle_request(self,request):
        self.owner.prepare(request)
        response=super().handle_request(request)
        self.owner.mark('headers')
        return response
