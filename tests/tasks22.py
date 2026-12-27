from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from luna.ui import Window
from luna.parallel import Tasks

app=QApplication([])
assert app.platformName()=='offscreen'
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    w=Window(Path(tmp))
    w.show()
    try:
        for i in range(100):
            QTest.qWait(10)
            if not w.job:break
        tasks=w.engine.tasks=Tasks(['Поиск','Документы'])
        tasks.scope=w.folder,w.chat
        QTest.keyClick(w.input,Qt.Key_J,Qt.ControlModifier|Qt.ShiftModifier)
        QTest.qWait(80)
        assert w.tasks_dialog and w.tasks_dialog.isVisible()
        buttons=[b for b in w.tasks_dialog.findChildren(QPushButton) if b.isVisible() and b.text()=='Остановить']
        assert len(buttons)==2
        buttons[0].click()
        assert tasks.stops['Поиск'].is_set() and not tasks.stops['Документы'].is_set()
        w.tasks_dialog.close()
        app.processEvents()
        print('Task panel and individual stop OK')
    finally:
        w.close()
