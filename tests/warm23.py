from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Event
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
assert app.platformName()=='offscreen'
gate=Event()
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start',side_effect=lambda *a:gate.wait(8)):
    w=Window(Path(tmp))
    try:
        w.show()
        if w.intro:w.intro.finish(True)
        for q,part in [('7+5','12'),('Что ты умеешь, Луна?','Доступно сейчас')]:
            w.input.setPlainText(q)
            w.send()
            app.processEvents()
            assert w.job and not w.job.args and part in w.history[-1][1]
    finally:
        gate.set()
        while w.job:app.processEvents()
        w.close()
