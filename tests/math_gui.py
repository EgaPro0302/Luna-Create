"""Run offscreen so the test clipboard never touches the user's session."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app = QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w = Window(Path(tmp))
    w.resize(620,560)
    w.show()
    try:
        def wait():
            start = perf_counter()
            while w.job:
                app.processEvents()
                sleep(.003)
                assert perf_counter()-start<5
            app.processEvents()
        wait()
        expected = str(1<<437)
        w.input.setPlainText('Сколько будет 2 в 437 степени?')
        start = perf_counter()
        w.send()
        wait()
        print('Qt ms',round((perf_counter()-start)*1000,2))
        for _ in range(2):
            assert expected in w.view.toPlainText(),w.view.toPlainText()
            assert w.view.horizontalScrollBar().maximum()==0
            w.copy_last()
            assert app.clipboard().text()==expected,app.clipboard().text()
            w.reload(w.chat)
            app.processEvents()
        assert len(expected)==132
        w.input.setPlainText('Сколько получится десять в третьей степени?')
        w.send()
        wait()
        from PySide6.QtCore import QUrl
        assert '10³ = 1000' in w.view.toPlainText()
        w.link(QUrl('snippet:'+str(max(w.links))))
        assert app.clipboard().text()=='10³ = 1000'
        print('Qt arithmetic, copy and reload OK')
    finally:
        w.close()
