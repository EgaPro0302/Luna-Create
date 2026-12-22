"""Isolated UI exercise. Pass a page count for a sustained OCR and cache test."""
from pathlib import Path
import sys
import tempfile
import time
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QWidget
from luna.library import Library,cached,forget
from luna.router import ASSETS
from test_documents_plus import make_pdf

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)
beats = []
timer = QTimer()
timer.timeout.connect(lambda:beats.append(time.monotonic()))
timer.start(40)


def wait(limit):
    start = time.monotonic()
    while dialog.job:
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic()-start<limit
    app.processEvents()
    print(dialog.status.text(),round(time.monotonic()-start,3),flush=True)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    count = int(sys.argv[1]) if len(sys.argv)>1 else 4
    path = root/'скан.pdf'
    make_pdf(path,count,True)
    parent = QWidget()
    parent.folder = root
    parent.paths = lambda:[str(path)]
    dialog = Library(parent)
    dialog.show()
    dialog.query.setText('Северный маяк')
    dialog.find.click()
    QTimer.singleShot(170,dialog.find.click)
    wait(8)
    assert 'остановлен' in dialog.status.text()
    assert not cached(dialog.cache)
    beats.clear()
    dialog.find.click()
    wait(count*10+60)
    print(dialog.view.toPlainText()[:240],flush=True)
    assert '7319' in dialog.view.toPlainText()
    assert f'стр. {count} (OCR)' in dialog.view.toPlainText()
    assert len(beats)>5
    print('beats',len(beats),'gap',max(b-a for a,b in zip(beats,beats[1:])),flush=True)
    dialog.find.click()
    wait(4)
    assert '7319' in dialog.view.toPlainText()
    assert cached(dialog.cache)==[str(path)]
    dialog.attach()
    assert dialog.selected==str(path)
    forget(dialog.cache,str(path))
    assert path.exists() and not cached(dialog.cache)
    dialog.close()
