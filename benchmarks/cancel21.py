import time,tempfile
from pathlib import Path
from luna.storage import database
from luna.engine import Engine
with tempfile.TemporaryDirectory() as t:
 root=Path(t);database(root).close();e=Engine(root)
 try:
  e.start()
  pid=e.process.pid; cancelled=False
  def emit(text):
   global cancelled,stop
   if not cancelled:
    stop=time.perf_counter();cancelled=True;e.cancel_request()
  try:e.answer([],'Объясни подробно как работает электрический двигатель',[],(1,False),emit,print,lambda:cancelled)
  except Exception as x: print(type(x).__name__)
  print('cancel ms',1000*(time.perf_counter()-stop))
  start=time.perf_counter();out=[]
  def receive(s):
   if not out:print('next TTFT ms',1000*(time.perf_counter()-start))
   out.append(s)
  e.answer([],'Назови столицу Франции одним словом.',[],(1,False),receive,print,lambda:False)
  print('same PID',pid==e.process.pid, ''.join(out))
 finally:e.close()
