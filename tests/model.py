"""Integration with llama.cpp. Run from the repository root."""
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from luna.engine import Engine
from luna.storage import database
from luna.context import build

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    database(root).close()
    e = Engine(root)
    try:
        with patch('luna.engine.RUNTIME', root):
            try:
                e.start()
            except ValueError:
                print('Missing weights detected')
            else:
                raise AssertionError
        e.start()
        assert e.limit==8192
        pieces = []
        e.answer([],'Как зовут моего дедушку?',[],(1,True),pieces.append,print,lambda:False)
        print('No facts:', ''.join(pieces),flush=True)
        assert any(word in "".join(pieces).lower() for word in ("нет", "не знаю", "не указ", "не сообщ", "не упом", "не располага"))
        with e.client() as c:
            msgs,n,_ = build(c,e.limit,[],'Текст. '*1450+' Ответь только цифрой 7.',[],[],lambda:False)
            print('input',n,flush=True)
            assert n>4096
            start = time.monotonic()
            out = c.post('/v1/chat/completions',json=dict(messages=msgs,max_tokens=16,temperature=0)).raise_for_status().json()
            print('generation',time.monotonic()-start,out['usage'],out['choices'][0]['message']['content'],flush=True)
            assert abs(out['usage']['prompt_tokens']-n)<=1
            status = Path(f'/proc/{e.process.pid}/status').read_text().splitlines()
            print([x for x in status if x.startswith(('VmRSS','VmHWM'))])
    finally:
        e.stop()
    for limit in (4096,16384):
        check = Engine(root,limit)
        try:
            check.start()
            assert check.limit==limit
            print('Window verified',limit)
        finally:
            check.stop()
    e = Engine(root,32768)
    try:
        e.start()
        print('Maximum window',e.limit)
        assert e.limit==32768
    finally:
        e.stop()
