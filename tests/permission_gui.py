"""Exercise real Qt handoff between worker and modal dialog without any capture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication,QTabWidget,QPushButton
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
    try:
        capture.side_effect = ValueError('Показ экрана отклонён в KDE.')
        window.sources.setCurrentText('Экран')
        window.input.setPlainText('Объясни ошибку')
        window.send()
        wait()
        assert window.sources.currentText()=='Авто'
        assert 'отклонён' in window.notice.text()
        assert window.input.toPlainText()=='Объясни ошибку'
        capture.assert_called_once()
        prefs = window.engine.access.settings()
        prefs.setValue('restore','old')
        def revoke():
            dialog = app.activeModalWidget()
            tabs = dialog.findChild(QTabWidget)
            assert tabs.tabText(tabs.currentIndex())=='Экран'
            next(b for b in tabs.currentWidget().findChildren(QPushButton) if b.text().startswith('Отозвать')).click()
            dialog.reject()
        QTimer.singleShot(100,revoke)
        window.screen_status.click()
        assert not prefs.contains('restore')
        assert window.engine.screen.state=='Остановлено'
        print('Screen denial and revoke OK')
    finally:
        window.close()
