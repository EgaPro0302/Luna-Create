"""Question from the reported failure. No live user data, no synthetic model answers."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window
from luna.qwen35 import PROFILE

app=QApplication([])
def wait():
    deadline=monotonic()+95
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()<deadline
    app.processEvents()
    assert not w.notice.text(),w.notice.text()

with TemporaryDirectory() as tmp:
    base=Path(tmp)
    d=base/'Desktop'
    d.mkdir()
    for i in range(104,0,-1):
        (d/f'Заметка {i:03}.txt').touch()
    (d/'000').mkdir()
    w=Window(base)
    try:
        w.show()
        wait()
        assert w.engine.model==PROFILE
        w.engine.tool_root=str(d)
        w.engine.access.grant(d,['list'])
        w.engine.desktop.inventory.root=d
        with patch.object(w.engine,'start',side_effect=AssertionError),patch.object(w.engine.desktop,'monitor',side_effect=AssertionError):
            for q,target in [('как называется 5 файл на рабочем столе?', [5]),
                             ('а 11-й?', [11]), ('А два последних?', [103,104]),
                             ('С 3 по 5',[3,4,5]), ('Назови 5 файлов на рабочем столе',[1,2,3,4,5]),
                             ('А файл №102?', [102]),('Сколько файлов на рабочем столе?',[])]:
                w.input.setPlainText(q)
                start=monotonic()
                w.send()
                wait()
                answer=w.history[-1][1]
                print(q,repr(answer),round(monotonic()-start,3),flush=True)
                assert answer==('\n'.join(f'Заметка {n:03}.txt' for n in target) or '104')
                assert answer in w.view.toPlainText()
    finally:
        w.close()
