"""Qt Enter to job completion, synthetic files only, deterministic interleaving."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from unittest.mock import patch
from collections import defaultdict
from statistics import median
import random,json
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window
from desktop_p0 import populate,FILES

app=QApplication([])
assert app.platformName()=='offscreen'
def pump():
    end=perf_counter()+10
    while w.job:
        app.processEvents()
        sleep(.002)
        assert perf_counter()<end
    app.processEvents()

with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'),patch('luna.ui.Job.ask',return_value=False):
    root=Path(tmp)
    desk=root/'desk'
    desk.mkdir()
    populate(desk)
    w=Window(root)
    try:
        w.show()
        pump()
        w.engine.tool_root=str(desk)
        w.engine.access.grant(desk,['list'])
        w.engine.desktop.inventory.root=desk
        w.effects['uiAudio']=False
        samples=defaultdict(list)
        rng=random.Random(22)
        cases=[('Что ты умеешь?','Я Luna.'),('Какой седьмой файл на рабочем столе по имени?',FILES[6]),
               ('Сколько будет 7+5?','12')]
        for i in range(31):
            rng.shuffle(cases)
            for q,expected in cases:
                if not i:
                    w.diagnose_next()
                w.input.setPlainText(q)
                start=perf_counter()
                QTest.keyClick(w.input,Qt.Key_Return)
                pump()
                elapsed=(perf_counter()-start)*1000
                assert w.usage.text()=='Выполнено' and expected in w.history[-1][1],w.history[-1]
                if not i:
                    for _ in range(10):
                        app.processEvents()
                        sleep(.005)
                    d=json.loads((root/'diagnostic.json').read_text())
                    assert d['calls']==0
                    print(q,d['first_paint'],d['last_paint'],flush=True)
                else:
                    samples[q].append(elapsed)
        for q,values in samples.items():
            print(q,len(values),*[round(v,2) for v in (median(values),sorted(values)[28],min(values),max(values))])
    finally:
        w.close()
