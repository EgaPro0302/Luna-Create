"""Exact elliptical follow-up with a one-off permission, including a cold restart."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QPushButton
from luna.ui import Window

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
prompts=[]
def approve():
    dialog=app.activeModalWidget()
    if dialog and dialog.windowTitle()=='Разрешение Luna':
        prompts.append(True)
        next(b for b in dialog.findChildren(QPushButton) if b.text()=='Разрешить').click()
timer=QTimer()
timer.timeout.connect(approve)
timer.start(25)

def wait():
    deadline=monotonic()+100
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()<deadline
    app.processEvents()
    assert not w.notice.text(),w.notice.text()

def ask(q,expected):
    w.input.setPlainText(q)
    w.send()
    wait()
    print(q,repr(w.history[-1][1]),flush=True)
    assert w.history[-1][1]==expected
    assert expected in w.view.toPlainText()

with TemporaryDirectory() as tmp:
    base=Path(tmp)
    d=base/'Desktop'
    d.mkdir()
    for name in ['11.zip','11 (1).zip','Река.txt','Яблоко.png','Маяк.md']:
        (d/name).touch()
    (d/'Ящик').mkdir()
    for turn in range(2):
        w=Window(base)
        try:
            w.show()
            wait()
            print('loaded',w.engine.model,flush=True)
            w.engine.tool_root=str(d)
            w.engine.desktop.inventory.root=d
            with patch.object(w.engine,'start',side_effect=AssertionError('unexpected inference')),patch.object(
                    w.engine.desktop,'monitor',side_effect=AssertionError('unexpected screen')):
                if not turn:
                    ask('как называются два первых файла на столе, посмтори','11 (1).zip\n11.zip')
                ask('как называются два последних?','Река.txt\nЯблоко.png')
                ask('А как называется третий?', 'Маяк.md')
                assert len(prompts)==turn+1
                print('one permission for the list, no new permission for follow-ups',flush=True)
        finally:
            w.close()
