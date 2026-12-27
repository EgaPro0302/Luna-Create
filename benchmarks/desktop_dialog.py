from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window
from desktop_p0 import QUESTIONS,populate,FILES
app=QApplication([])
def wait():
    end=monotonic()+125
    while w.job or w.intro:
        app.processEvents()
        assert monotonic()<end
        sleep(.01)
    app.processEvents()
def ask(q):
    start=monotonic()
    w.input.setPlainText(q)
    w.send()
    wait()
    print(round(monotonic()-start,3),w.history[-1][2],flush=True)
    assert not w.notice.text()
    return w.history[-1][1]
with TemporaryDirectory() as tmp:
    root=Path(tmp)
    d=root/'Desktop'
    d.mkdir()
    populate(d)
    w=Window(root)
    try:
        w.show()
        wait()
        e=w.engine
        e.tool_root=str(d)
        e.access.grant(d,['list'])
        e.desktop.inventory.root=d
        assert ask('как дела')
        with patch.object(e,'start',side_effect=AssertionError),patch.object(e.screen,'collect',side_effect=AssertionError),patch('luna.file_tools.snapshot',side_effect=AssertionError):
            assert ask(QUESTIONS[0])=='\n'.join(FILES[i] for i in (1,6,10))
            assert ask(QUESTIONS[1])=='4'
            assert ask(QUESTIONS[2])=='Считать по имени? По расположению значков пока определить не могу.'
            assert ask('По имени')==FILES[6]
            print('Real dialog OK')
    finally:
        w.close()
