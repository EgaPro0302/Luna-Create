"""Real Enter events. Hold the first job briefly to force a burst in one chat."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
def wait(condition):
    end=monotonic()+12
    while not condition():
        app.processEvents()
        sleep(.003)
        assert monotonic()<end
    app.processEvents()

def submit(q):
    w.input.setPlainText(q)
    QTest.keyClick(w.input,Qt.Key_Return)

with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    p=Path(tmp)
    root=p/'контроль'
    root.mkdir()
    w=Window(p)
    w.show()
    try:
        wait(lambda:not w.job)
        w.engine.tool_root=str(root)
        w.engine.access.grant(root)
        requests=[f'Найди файлы Контроль{i}' for i in range(10)]
        for i in range(10):
            (root/f'Контроль{i}.txt').write_text('строка')
        original=w.engine.answer
        for stop in (False,True):
            gate=Event()
            seen=[]
            def run(*args,**kw):
                seen.append(args[1])
                assert gate.wait(4)
                return original(*args,**kw)
            with patch.object(w.engine,'answer',side_effect=run):
                for q in requests:
                    submit(q)
                assert len(w.command_queue)==9
                wait(lambda:bool(seen))
                if stop:
                    submit('Стоп')
                gate.set()
                wait(lambda:not w.job)
                assert not w.command_queue
                assert seen==(requests[:1] if stop else requests),seen
                if not stop:
                    messages=[r[0] for r in w.db.execute("SELECT body FROM messages WHERE role='user' ORDER BY id")]
                    assert messages==requests,messages
                print('PASS',len(seen),'started, stop',stop)
    finally:
        if w.job:
            w.emergency()
            wait(lambda:not w.job)
        w.close()
