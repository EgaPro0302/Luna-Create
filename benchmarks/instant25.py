"""Fresh synthetic prompts. Measure Engine latency, excluding GUI and server startup."""
from contextlib import closing
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import Mock
from luna.access import Access
from luna.config import build_id
from luna.desktop import DesktopAgent
from luna.engine import Engine
from luna.metrics import Trace,current
from luna.qwen35 import PROFILE
from luna.storage import database


def measure(n=50):
    results={}
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        base=root/'Desktop'
        base.mkdir()
        with closing(database(root)):
            pass
        e=Engine(root,model=PROFILE)
        try:
            e.threads=2
            e.start=Mock(side_effect=AssertionError('unexpected model request'))
            e.approve=Mock(side_effect=AssertionError('unexpected file action'))
            e.tool_root=str(base)
            e.desktop=DesktopAgent(e)
            e.desktop.inventory.root=base
            e.access=Access(root)
            for i in range(n):
                questions=[
                    ('python','Что вернёт Python для выражения len(set([1,1,2,3]))? Ответь только числом.','3'),
                    ('minutes','Сколько минут проходит с 22:35 до 00:15? Ответь числом.','100'),
                    ('generated',f'Реши уравнение 5x+{i}={10*i+i}. Только ответ.',str(2*i)),
                ]
                for chat,(case,text,reference) in enumerate(questions,1):
                    trace=Trace(selected_id=PROFILE,epoch=i,chat_key=str(chat))
                    parts=[]
                    token=current.set(trace)
                    try:
                        start=perf_counter()
                        e.answer([],text,[],(chat,True,'Авто',PROFILE,PROFILE,True,True),parts.append,lambda _:None,lambda:False)
                        elapsed=(perf_counter()-start)*1000
                    finally:
                        current.reset(token)
                    assert not trace.calls and ''.join(parts)==reference and e.outcome=='ok'
                    results.setdefault(case,[]).append(elapsed)
            assert not e.start.called and not e.approve.called
        finally:
            e.close()
    return dict(build=build_id(),iterations=n,calls=0,ms={k:dict(first=round(v[0],4),
        median=round(median(v),4),p95=round(sorted(v)[(95*n+99)//100-1],4),max=round(max(v),4))
        for k,v in results.items()})


if __name__=='__main__':
    print(json.dumps(measure()))
