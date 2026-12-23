"""Use a failing process and real llama-server in one disposable Qt project."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QSettings,Qt
from luna.ui import Window,Job
from luna.config import MODEL
from luna.projects import create,switch
from luna.qwen35 import PROFILE

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
def wait():
    limit=monotonic()+100
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()<limit
    app.processEvents()

def select(model):
    index=w.model_picker.findData(model)
    assert index>=0
    w.model_picker.setCurrentIndex(index)
    w.model_picker.activated.emit(index)
    wait()

with TemporaryDirectory() as tmp:
    root=Path(tmp)
    p=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    p.setValue('model',MODEL)
    p.setValue('size',15)
    p.sync()
    project=create(root,'Проверка','')
    fake=root/'incompatible'
    fake.mkdir()
    (fake/'llama-server').symlink_to('/usr/bin/false')
    w=Window(root)
    try:
        wait()
        switch(w,project)
        w.input.setPlainText('Столица Италии? Одним словом.')
        w.send()
        wait()
        assert 'Рим' in w.history[-1][1]
        before=w.history.copy()
        old=Job(w.engine)
        old.piece.connect(w.chunk,Qt.QueuedConnection)
        old.preview.connect(w.preview_chunk,Qt.QueuedConnection)
        old.piece.emit('late')
        old.preview.emit('late')
        with patch('luna.engine.RUNTIME',fake):
            select(PROFILE)
            assert 'запустить llama-server' in w.notice.text(),w.notice.text()
            assert 'late' not in w.partial
        select(MODEL)
        assert w.engine.process.poll() is None and w.history==before
        w.close()
        w=Window(root)
        wait()
        assert w.folder==project and w.settings.value('size',type=int)==15
        assert w.engine.model==MODEL and w.history==before
        print('failed backend, late signals, model recovery, chat, project and settings OK')
    finally:
        w.close()
