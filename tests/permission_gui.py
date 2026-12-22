"""Exercise real Qt handoff between worker and modal dialog without any capture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QPlainTextEdit,QPushButton
from luna.ui import Window,ASSETS

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait():
    deadline = monotonic()+8
    while window.job:
        app.processEvents()
        sleep(.01)
        assert monotonic()<deadline
    app.processEvents()


with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'),patch('luna.vision.verify'), \
        patch('luna.vision.capture') as capture:
    window = Window(Path(tmp))
    window.show()
    wait()
    seen = []

    def deny():
        dialog = app.activeModalWidget()
        if dialog:
            seen.append(dialog.findChild(QPlainTextEdit).toPlainText())
            default = next(b for b in dialog.findChildren(QPushButton) if b.isDefault())
            assert default.text()=='Отмена'
            default.click()

    timer = QTimer(interval=25)
    timer.timeout.connect(deny)
    timer.start()
    try:
        window.sources.setCurrentText('Экран')
        window.input.setPlainText('Объясни ошибку')
        window.send()
        wait()
        assert len(seen)==1 and 'KDE' in seen[0]
        assert window.sources.currentText()=='Авто'
        assert 'отменён' in window.notice.text()
        assert window.input.toPlainText()=='Объясни ошибку'
        capture.assert_not_called()
        print('Screen denial OK')
    finally:
        window.close()
