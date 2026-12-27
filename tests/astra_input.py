from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
import json,time
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    p=Path(tmp)
    w=Window(p)
    w.show()
    def wait():
        deadline=time.monotonic()+8
        while w.job:
            app.processEvents()
            time.sleep(.002)
            assert time.monotonic()<deadline
    try:
        wait()
        w.diagnose_next()
        assert not w.transcript_final('001','Открой',False)
        assert w.transcript_final('001','Как тебя зовут?')
        wait()
        assert w.history[-1][1]=='Я Luna.'
        assert not w.transcript_final('001','Открой приложение')
        data=(p/'diagnostic.json').read_text()
        assert 'зовут' not in data and tmp not in data and json.loads(data)['route']=='identity'
        assert w.transcript_final('002','Сколько будет 7+5?')
        wait()
        assert '12' in w.history[-1][1] and data==(p/'diagnostic.json').read_text()
        assert len(w.history)==4
        print('Final text, duplicate, one-shot redacted diagnostics OK')
    finally:w.close()
