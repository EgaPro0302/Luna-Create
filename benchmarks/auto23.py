"""Measure selection overhead, server reuse and full responses on synthetic questions."""
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock
import json
from luna.config import MODEL
from luna.engine import Engine
from luna.metrics import Trace,current
from luna.qwen35 import PROFILE

for policy,default in [('Авто',MODEL),('',PROFILE),('Авто',PROFILE)]:
    with TemporaryDirectory() as tmp:
        e=Engine(Path(tmp),model=PROFILE)
        try:
            e.start()
            for i,(query,answer) in enumerate([('Назови столицу Франции одним словом.','париж'),
                                               ('Назови столицу Италии одним словом.','рим')]):
                t=Trace()
                out=[]
                token=current.set(t)
                before=e.process
                e.answer([],query,[],(1,False,'Авто',policy,default,False,False),out.append,Mock(),lambda:False)
                current.reset(token)
                print(json.dumps(dict(policy=policy,default=default,case=i,actual=e.model,
                      reused=before is e.process,correct=answer in ''.join(out).casefold(),
                      first=t.ttft,total=t.finish(e.outcome)['total'],startup=t.startup)),flush=True)
        finally:
            e.close()
