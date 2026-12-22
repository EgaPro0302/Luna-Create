"""Run explicitly. Only permit operations on a fresh disposable desktop file."""
import tempfile
import time
import uuid
from pathlib import Path
from PySide6.QtWidgets import QApplication,QPlainTextEdit
from PySide6.QtCore import QTimer
from luna.ui import Window,ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait():
    deadline = time.monotonic()+100
    while window.job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<deadline
    app.processEvents()
    assert not window.notice.text(),window.notice.text()


with tempfile.TemporaryDirectory() as tmp:
    window = Window(Path(tmp))
    window.show()
    name = 'luna'+uuid.uuid4().hex[:6]+'.txt'
    path = Path(window.desktop)/name
    assert not path.exists() and not path.is_symlink()
    seen = []

    def confirm():
        dialog = app.activeModalWidget()
        if dialog:
            text = dialog.findChild(QPlainTextEdit).toPlainText()
            seen.append(text)
            if text==str(path)+'\n\n'+expected:
                dialog.accept()
            else:
                dialog.reject()

    timer = QTimer(interval=30)
    timer.timeout.connect(confirm)
    timer.start()
    try:
        wait()
        for query,expected in [(f'Создай на рабочем столе файл {name} и запиши туда Hello, Egor','Hello, Egor'),
                               (f'Прочитай {name} и скажи, что в нём написано',''),
                               (f'Перезапиши {name} текстом Проверка','Проверка')]:
            window.input.setPlainText(query)
            window.send()
            wait()
            print(window.history[-1],flush=True)
            assert path.read_text()==(expected or 'Hello, Egor')
            answer = window.history[-1][1]
            assert expected or 'Hello, Egor' in answer
            if expected:
                assert name in answer and 'не могу' not in answer
                assert ('Файл создан' if expected=='Hello, Egor' else 'Содержимое заменено') in answer
        assert len(seen)==3
    finally:
        print(seen)
        if path.exists() and path.read_text() in ('Hello, Egor','Проверка'):
            path.unlink()
        window.close()
