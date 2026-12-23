"""Switch real servers from the comparison window, verifying disk path and chat."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from PySide6.QtWidgets import QApplication
from luna.config import MODEL,LARGER_MODEL,available_models
from luna.qwen35 import PROFILE
from luna.ui import Window

os.environ['LUNA_COMPARE']='1'
app = QApplication([])
app.setQuitOnLastWindowClosed(False)


def wait():
    start = monotonic()
    while w.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()-start<150
    assert not w.notice.text(),w.notice.text()


with TemporaryDirectory() as tmp:
    w = Window(Path(tmp))
    w.show()
    try:
        wait()
        models = available_models()
        if PROFILE in models:
            assert w.engine.model==PROFILE
        root=Path(tmp)/'Desktop'
        root.mkdir()
        for name in ('Роза','Бук','Лён','Мята'):
            (root/(name+'.txt')).touch()
        w.engine.tool_root=str(root)
        w.engine.access.grant(root)
        w.engine.desktop.inventory.root=root
        turns=[('Как называется первый файл на рабочем столе?','Бук.txt'),
               ('А второй?', 'Лён.txt'), ('Назови два последних файла','Мята.txt\nРоза.txt')]
        for n,model in enumerate(reversed(models)):
            if w.model_picker.currentData()!=model:
                prev = w.engine.process
                w.model_picker.setCurrentIndex(w.model_picker.findData(model))
                w.model_picker.activated.emit(w.model_picker.currentIndex())
                wait()
                assert prev.poll() is not None
            q,expected=turns[n]
            w.input.setPlainText(q)
            w.send()
            wait()
            assert w.history[-1][1]==expected,w.history[-1][1]
            print(q,repr(expected),flush=True)
            w.input.setPlainText('Столица Италии? Ответь одним словом.')
            w.send()
            wait()
            with w.engine.client() as c:
                gguf = Path(c.get('/props').json()['model_path']).name
                assert gguf=={MODEL:'qwen.gguf',LARGER_MODEL:'qwen-3b.gguf',PROFILE:'qwen-4b.gguf'}[model]
                assert c.get('/v1/models').json()['data'][0]['id']==model
            assert w.history[-1][0]=='assistant'
            print(model,gguf,repr(w.history[-1][1][:48]),flush=True)
        w.close()
        w = Window(Path(tmp))
        wait()
        assert w.engine.model==MODEL and len(w.history)==4*len(models)
        print('restart OK')
    finally:
        w.close()
