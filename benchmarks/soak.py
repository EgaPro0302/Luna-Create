"""Twenty-minute local soak. No capture or access to existing documents."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from luna.access import Access
from luna.engine import Engine
from luna.storage import database
from luna.resources import ResourceManager
from luna.vision import NAME, verify, describe, encode
from PySide6.QtCore import QBuffer,QIODevice
from PySide6.QtGui import QImage

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    database(root).close()
    files = root/'Desktop'
    files.mkdir()
    e = Engine(root)
    e.access = Access(root)
    e.access.grant(files)
    e.tool_root = str(files)
    e.approve = lambda *_:False
    monitor = ResourceManager(e)
    verify(lambda:False)
    v = Engine(limit=4096,model=NAME)
    start = monotonic()
    i = 0
    try:
        while monotonic()-start<1200:
            load = monitor.sample()
            if (load.cpu_temp or 0)>=90 or load.available<2*1024**3:
                raise RuntimeError('Resource limit')
            def ask(q,cancel=False):
                out = []
                e.answer([],q,[],(1,False),out.append,lambda _:None,lambda:cancel)
                return ''.join(out)
            chat = ask('Назови столицу Франции одним словом.')
            name = f'test{i}.txt'
            ask(f'Создай файл {name} и запиши туда «Номер {i}»')
            try:
                ask('Добавь строку «СТОП»',True)
            except InterruptedError:
                pass
            assert (files/name).read_text()==f'Номер {i}'
            assert f'Номер {i}' in ask('Прочитай '+name)
            vision = None
            if i%5==0:
                v.start()
                image = QImage(320,240,QImage.Format_RGB32)
                image.fill('red')
                buf = QBuffer()
                buf.open(QIODevice.WriteOnly)
                image.save(buf,'PNG')
                with v.client() as client:
                    vision = 'красн' in describe(client,encode(bytes(buf.data())),'Назови цвет одним словом.').lower()
            load = monitor.sample()
            print(json.dumps(dict(seconds=round(monotonic()-start),cycle=i,chat='Париж' in chat,
                vision=vision,rss=load.rss>>20,ram=load.available>>20,temp=load.cpu_temp)),flush=True)
            i += 1
            sleep(18)
    finally:
        e.close()
        v.close()
