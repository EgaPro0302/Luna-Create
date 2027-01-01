"""Existing Engine entry and real atomic writes. No permission prompts, model or OS effects outside tmp."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch,Mock
from luna.config import profiles,VERSION
from luna.engine import Engine
from luna.access import Access
from luna.file_tools import publish

def run(model):
    with TemporaryDirectory() as tmp:
        folder=Path(tmp)
        root=folder/'Проект 1'
        root.mkdir()
        e=Engine(folder,model=model)
        e.access=Access(folder)
        e.access.grant(root)
        e.tool_root=str(root)
        e.start=Mock(side_effect=AssertionError('unexpected model'))
        e.approve=Mock(return_value=False)
        def marked(*args,**kw):
            nonlocal first
            if first is None:
                first=perf_counter()-start
            return publish(*args,**kw)
        try:
            for i in range(21):
                first=None
                name=f'Заметка{i:02}.txt'
                text=f'Создай файл {name} и запиши туда «Календарь {i}»'
                chunks=[]
                with patch('luna.file_tools.publish',marked):
                    start=perf_counter()
                    e.answer([],text,[],(1,False),chunks.append,lambda *_:None,lambda:False)
                    assert e.outcome=='ok' and (root/name).read_text()==f'Календарь {i}'
                    total=perf_counter()-start
                assert first is not None
                print(json.dumps(dict(profile=profiles()[model].title,version=VERSION,index=i,first=first,
                                      total=total,calls=e.start.call_count,approvals=e.approve.call_count,
                                      result='verified'),ensure_ascii=False))
        finally:
            e.close()

if __name__=='__main__':
    for model in profiles():
        run(model)
