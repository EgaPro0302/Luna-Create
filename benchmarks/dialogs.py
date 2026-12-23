"""Comparable cold server starts, hot chat and verified file turns with isolated data."""
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from luna.config import available_models
from luna.engine import Engine
from luna.resources import ResourceManager
from luna.storage import database
from luna.access import Access

model = available_models()[int(sys.argv[1])]
threads = int(sys.argv[2])
for cycle in range(int(sys.argv[3])):
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        database(root).close()
        files = root/'files'
        files.mkdir()
        e = Engine(root,8192,model)
        e.threads = threads
        e.tool_root = str(files)
        e.access = Access(root)
        e.access.grant(files)
        e.approve = lambda *_:False
        meter = ResourceManager(e)
        try:
            for i in range(-1,7):
                if i>=0:
                    question = (f'Назови столицу Франции одним словом. Номер задания {cycle*10+i}.'
                                if i<6 else 'Создай файл sample.txt и запиши туда Hello')
                pieces = []
                meter.sample()
                start = monotonic()
                if i<0:
                    e.start()
                else:
                    e.answer([],question,[],(1,False),lambda s:pieces.append((monotonic(),s)),lambda _:None,lambda:False)
                duration = monotonic()-start
                end = meter.sample()
                answer = ''.join(s for _,s in pieces)
                correct = (None if i<0 else answer.strip(' .!\n')=='Париж' if i<6 else
                           (files/'sample.txt').read_bytes()==b'Hello')
                tokens = None
                if 0<=i<6:
                    with e.client() as c:
                        tokens = len(c.post('/tokenize',json=dict(content=answer)).json()['tokens'])
                print(json.dumps(dict(model=model,threads=threads,cycle=cycle,
                    case='load' if i<0 else 'first' if i==0 else 'warm' if i<6 else 'file',
                    total_ms=round(duration*1000,2),first_ms=round((pieces[0][0]-start)*1000,2) if pieces else None,
                    tokens=tokens,cpu=round(end.luna_cpu,1),rss_mib=end.rss>>20,
                    available_mib=end.available>>20,temp=end.cpu_temp,correct=correct)),flush=True)
                if end.cpu_temp and end.cpu_temp>=90:
                    raise RuntimeError('Temperature limit')
        finally:
            e.close()
