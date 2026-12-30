"""Go through the actual permission dialog, browser anchor, input and database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication,QPushButton
from luna.ui import Window

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
approvals=[]


def allow():
    dialog=app.activeModalWidget()
    if dialog and dialog.windowTitle()=='Разрешение Luna':
        approvals.append(dialog.windowTitle())
        next(b for b in dialog.findChildren(QPushButton) if b.text()=='Разрешить').click()


def wait():
    deadline=monotonic()+12
    while window.job:
        app.processEvents()
        sleep(.005)
        assert monotonic()<deadline
    app.processEvents()
    assert not window.notice.text(),window.notice.text()


def send(q):
    window.input.setPlainText(q)
    QTest.keyClick(window.input,Qt.Key_Return)
    wait()
    assert window.history[-2][1]==q
    return window.history[-1][1]


timer=QTimer(app)
timer.timeout.connect(allow)
timer.start(15)
with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'),patch('luna.vision.capture',side_effect=AssertionError):
    root=Path(tmp)
    d=root/'Рабочий стол'
    d.mkdir()
    for i in range(42,0,-1):
        (d/f'файл {i}.txt').touch()
        (d/f'папка {i}').mkdir()
    (d/'окно.desktop').touch()
    window=Window(root)
    window.show()
    try:
        wait()
        engine=window.engine
        engine.tool_root=str(d)
        engine.access.revoke()
        engine.desktop.inventory.root=d
        with patch.object(engine,'start',side_effect=AssertionError('No inference on listings')):
            q='Какие файлы на моём рабочем столе?'
            assert 'Показаны 5 из 42' in send(q)
            assert '6. файл 6.txt' in send('Покажи ещё')
            assert send('Седьмой из них')=='файл 7.txt'
            assert len(approvals)==1
            assert 'Показаны 5 из 42' in send(q)
            view=window.view
            assert view.toPlainText().count('Раскрыть весь список')==1
            assert view.toPlainText().count('Показать ещё')==1
            cursor=view.document().find('Раскрыть весь список')
            assert not cursor.isNull(),view.toPlainText()[-330:]
            cursor.clearSelection()
            cursor.movePosition(QTextCursor.Left,QTextCursor.MoveAnchor,6)
            view.setTextCursor(cursor)
            view.ensureCursorVisible()
            app.processEvents()
            point=view.cursorRect(cursor).center()
            assert view.anchorAt(point)=='expand:files',view.anchorAt(point)
            QTest.mouseClick(view.viewport(),Qt.LeftButton,pos=point)
            wait()
            assert '1. файл 1.txt' in window.history[-1][1]
            assert '42. файл 42.txt' in window.history[-1][1]
            assert '42. файл 42.txt' in view.toPlainText()
            assert not window.input.toPlainText()
            assert len(approvals)==2
            assert '42. файл 42.txt' in send('какие файлы на моем рабочем столе, по расчету')
            assert 'уже показан' in send('Покажи ещё')
            assert len(approvals)==3
            assert not engine.access.allows(d,'list_directory')
            assert window.db.execute('SELECT count(*) FROM file_receipts').fetchone()[0]==0
            print('Qt · desktop listing, consent, continue, full link and count OK')
    finally:
        window.close()
