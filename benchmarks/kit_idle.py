"""Window-only CPU cost in a disposable Qt profile. Percent of one logical CPU."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time,monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())


def pump(duration):
    start = monotonic()
    while monotonic()-start<duration:
        app.processEvents()
        sleep(.008)


with TemporaryDirectory() as tmp, patch('luna.engine.Engine.start'):
    w = Window(Path(tmp))
    w.show()
    try:
        for reduced in (False,True):
            w.effects['reduce'] = reduced
            w.activity('idle')
            pump(.5)
            start,cpu = monotonic(),process_time()
            pump(4)
            print(app.platformName(),w.size(),reduced,round(100*(process_time()-cpu)/(monotonic()-start),2),flush=True)
            assert w.moon.clock.isActive()!=reduced
    finally:
        w.close()
