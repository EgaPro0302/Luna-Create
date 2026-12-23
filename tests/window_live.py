"""Select the test window in KDE. No saved access or model needed."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from PySide6.QtWidgets import QApplication,QLabel
from luna.access import Access
from luna.capture import ScreenCaptureManager

app = QApplication([])
window = QLabel('   Luna · Проверка отдельного окна   ')
window.setWindowTitle('Luna · Проверка отдельного окна')
window.resize(640,360)
window.show()
with TemporaryDirectory() as tmp:
    access = Access(Path(tmp))
    access.settings().setValue('source',2)
    access.settings().setValue('screen',False)
    m = ScreenCaptureManager(access)
    try:
        m.start()
        start = monotonic()
        while not m.frames and not m.error and monotonic()-start<100:
            app.processEvents()
            sleep(.03)
        print(m.state,m.source_name,m.error)
        assert m.frames and m.source==2
    finally:
        m.stop(revoke=True,shutdown=True)
        window.close()
