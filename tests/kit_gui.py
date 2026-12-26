"""Exercise the reference states with disposable data and real file reads."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window,ASSETS
from luna.qwen35 import PROFILE

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())


def wait(seconds=.1):
    end = time.monotonic()+seconds
    while time.monotonic()<end:
        app.processEvents()
        time.sleep(.005)


def shot(name):
    if directory:=os.getenv('LUNA_SCREEN_DIR'):
        w.grab().save(str(Path(directory)/(name+'.png')))


with tempfile.TemporaryDirectory() as tmp, patch('luna.engine.Engine.start'):
    root = Path(tmp)
    w = Window(root)
    w.sound.player = None
    w.resize(1600,900)
    w.show()
    try:
        wait(.4)
        folder = root/'Desktop'
        folder.mkdir()
        w.engine.tool_root = str(folder)
        w.engine.desktop.inventory.root = folder
        w.engine.access.grant(folder)
        poem = """В окне осталась полоса
Холодного заката.
И отражают небеса
Огни ночного сада.

Луна скользит над тишиной,
Касаясь крыш едва.
И под серебряной луной
Рождаются слова."""
        for name,h,m in [('подарок.zip',14,32),('помощь.txt',13,18),('читать.txt',11,4)]:
            path = folder/name
            path.write_text(poem if h==11 else 'Пример')
            stamp = time.mktime((2026,12,25,h,m,0,0,0,-1))
            os.utime(path,(stamp,stamp))
        with w.db:
            for i,title in enumerate(('План разработки Luna','Конспект по материаловедению','Презентация о Backend'),1):
                w.db.execute("INSERT INTO chats VALUES(NULL,?,datetime('now','localtime',?))",(title,'-1 day' if i==3 else f'-{i} minutes'))
        w.reload(w.chat)
        if (index:=w.model_picker.findData(PROFILE))>=0:
            w.settings.setValue('route/'+w.folder.name,PROFILE)
            w.sync_picker()
        wait()
        print(app.platformName(),w.size(),w.devicePixelRatio(),flush=True)
        origin = w.kit.panel.mapTo(w,w.kit.panel.rect().topLeft())
        if w.size().toTuple()==(1600,900):
            assert origin.toTuple()==(536,572)
        else:
            assert w.devicePixelRatio()>1 and w.width()>=900
            assert abs(2*origin.x()+w.kit.panel.width()-w.sidebar.width()-w.width())<=1
            assert origin.y()==w.height()-205-(98 if w.height()<800 else 123)
        assert w.kit.panel.rect().contains(w.input.geometry())
        assert not w.go.isEnabled()
        shot('05')
        w.input.setPlainText('Назови три последних файла на рабочем столе.')
        QTest.keyClick(w.input,Qt.Key_Return)
        wait(1)
        assert not w.job,w.notice.text()
        files = w.kit.files
        assert [x.display_name for x in files.items]==['подарок.zip','помощь.txt','читать.txt'],w.history
        shot('10')
        QTest.mouseClick(files.rows.viewport(),Qt.LeftButton,pos=files.rows.visualItemRect(files.rows.item(2)).center())
        wait(.85)
        assert files.body.toPlainText()==poem,files.body.toPlainText()
        assert files.panel.mapTo(w,files.panel.rect().topLeft()).x()==w.width()-432
        shot('11')
        w.input.setPlainText('Черновик')
        QTest.keyClick(w.input,Qt.Key_Escape)
        wait(.7)
        assert files.panel.isHidden() and w.input.toPlainText()=='Черновик'
        path.write_text('Подмена')
        files.select(files.rows.item(2))
        wait(.7)
        assert not files.open.isEnabled() and 'Подмена' not in files.body.toPlainText()
        files.close_btn.click()
        w.input.clear()
        wait(.7)
        shot('14')
        QTest.keyClick(w.input,Qt.Key_N,Qt.ControlModifier)
        wait(.85)
        assert not w.history
        shot('15')
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QInputMethodEvent
        from PySide6.QtWidgets import QMessageBox
        from luna.memory import facts
        w.input.setPlainText('Запомни: люблю поездки на поезде')
        app.sendEvent(w.input,QInputMethodEvent('т',[]))
        QTest.keyClick(w.input,Qt.Key_Return)
        assert not facts(w.db)
        app.sendEvent(w.input,QInputMethodEvent())
        w.input.setPlainText('Запомни: люблю поездки на поезде')
        w.send()
        assert len(facts(w.db))==1
        w.input.setPlainText('Забудь факт: люблю поездки на поезде')
        for choice in (QMessageBox.No,QMessageBox.Yes):
            QTimer.singleShot(20,lambda: app.activeModalWidget().button(choice).click())
            w.send()
            assert bool(facts(w.db))==(choice==QMessageBox.No)
        assert not w.db.execute('SELECT * FROM fact_log').fetchall()
        with w.db:
            for index in range(100):
                w.db.execute("INSERT INTO chats VALUES(NULL,?,datetime('now'))",(str(index)+' Диалог'*25,))
        w.reload(w.chat)
        if app.platformName()=='offscreen':
            for width,height in ((1280,720),(1920,1080)):
                w.resize(width,height)
                wait(.3)
                assert w.kit.panel.rect().contains(w.input.geometry())
                assert w.rect().contains(w.kit.panel.mapTo(w,w.kit.panel.rect().bottomRight()))
        print('Qt input, inventory, preview, revision, Esc, Ctrl+N OK')
    finally:
        w.close()
