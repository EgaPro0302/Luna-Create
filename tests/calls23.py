from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import Mock,patch
from luna.engine import Engine
from luna.metrics import Trace,current
from luna.access import Access
import httpx
def handle(request):
    if request.url.path=='/apply-template':return httpx.Response(200,json={'prompt':'x'})
    if request.url.path=='/tokenize':return httpx.Response(200,json={'tokens':[1]})
    assert request.url.path=='/v1/chat/completions'
    return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"OK"},"finish_reason":"stop"}]}\n')
with TemporaryDirectory() as tmp:
    e=Engine(Path(tmp))
    e.access=Access(tmp)
    e.tool_root=tmp
    e.approve=Mock()
    e.start=Mock()
    e.client=lambda:httpx.Client(base_url='http://localhost',transport=httpx.MockTransport(handle))
    for q in ('Что такое файл?','Откуда берётся роса?','Сколько будет 7+5?','Что ты умеешь?'):
        t=Trace()
        token=current.set(t)
        e.answer([],q,[],(1,False,'Авто','',e.model,False,False),Mock(),Mock(),lambda:False)
        current.reset(token)
        assert t.calls==(1 if q.startswith(('Что такое','Откуда')) else 0)
    e.close()
