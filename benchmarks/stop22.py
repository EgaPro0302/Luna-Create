"""Stop a live local stream twice, then close the disposable profile."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter,sleep
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt,QSettings
from luna.ui import Window
from luna.config import MODEL

app=QApplication([])
assert app.platformName()=='offscreen'
def pump(until):
    limit=perf_counter()+90
    while not until():
        app.processEvents()
        sleep(.002)
        assert perf_counter()<limit

with TemporaryDirectory() as tmp:
    folder=Path(tmp)
    settings=QSettings(str(folder/'window.ini'),QSettings.IniFormat)
    settings.setValue('model',MODEL)
    settings.setValue('effects/uiAudio',False)
    settings.sync()
    w=Window(folder)
    w.show()
    try:
        pump(lambda:not w.job)
        server=w.engine.process
        for i in range(2):
            w.input.setPlainText('Расскажи о физике звука подробно и приведи пять примеров.')
            QTest.keyClick(w.input,Qt.Key_Return)
            pump(lambda:w.partial or not w.job)
            assert w.job and w.engine.stream_socket and w.engine.process is server
            start=perf_counter()
            w.action()
            pump(lambda:not w.job)
            print('stop ms',round(1000*(perf_counter()-start),2),'server reused',server.poll() is None,flush=True)
            assert server.poll() is None and not w.engine.serving
    finally:
        w.close()
        pump(lambda:not w.job)
        app.processEvents()
    assert server.poll() is not None
    print('Server exited')
