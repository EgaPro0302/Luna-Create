"""Exercise the real composer, including the narrowest preview and persisted mode."""
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from unittest.mock import patch
import os

from PySide6.QtCore import Qt,QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS
from luna.thinking import AUTO,DEEP,FAST,LABELS

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyleSheet((ASSETS/'style.qss').read_text())


def wait(w):
    end=monotonic()+8
    while w.job:
        assert monotonic()<end
        app.processEvents()
        sleep(.003)
    app.processEvents()


def check(w):
    kit=w.kit
    target=w.thinking_picker
    for width,height,preview,expanded,show_chip in (
        (1600,930,0,True,False),(900,620,0,True,True),(1120,740,1,True,True),
        (1240,800,1,False,False),(1360,800,1,True,True),(1920,1080,0,True,True)):
        w.resize(width,height)
        app.processEvents()
        kit.preview=preview
        kit.expanded=expanded
        w.chip.setVisible(show_chip)
        kit.adjust()
        widgets=[w.input,w.add,w.go,target,w.model_picker,kit.mic]+([w.chip] if show_chip else [])
        for widget in widgets:
            assert widget.isVisible()
            assert kit.panel.rect().contains(widget.geometry()),(widget,widget.geometry(),kit.panel.rect())
        for a,b in combinations(widgets,2):
            assert not a.geometry().intersects(b.geometry()),(a,b,a.geometry(),b.geometry())
        assert target.width()>=target.fontMetrics().horizontalAdvance(target.currentText())+20
        assert kit.thinking_chevron.isVisible()
        if os.getenv('LUNA_PICKER_PREVIEW'):
            kit.panel.grab().save(os.path.join(os.environ['LUNA_PICKER_PREVIEW'],f'{width}-{target.currentData()}.png'))


def select(w,key):
    picker=w.thinking_picker
    picker.setCurrentIndex(picker.findData(key))
    picker.activated.emit(picker.currentIndex())
    app.processEvents()
    assert w.engine.thinking==picker.currentData()==key
    assert w.settings.value('thinking')==key


with TemporaryDirectory() as tmp,patch('luna.engine.Engine.start') as start:
    folder=Path(tmp)
    window=Window(folder)
    window.show()
    try:
        wait(window)
        picker=window.thinking_picker
        assert picker.accessibleName()=='Режим мышления'
        assert [picker.itemText(i) for i in range(picker.count())]==list(LABELS.values())
        assert picker.currentData()==window.engine.thinking==AUTO
        check(window)
        before=window.enter_scope()
        start.reset_mock()
        model=window.engine.model
        with patch.object(window.engine,'interrupt',side_effect=AssertionError('no reload')):
            for key in (FAST,DEEP):
                select(window,key)
                check(window)
                assert window.enter_scope()!=before
                assert window.engine.model==model
            window.chip.hide()
            window.input.setPlainText('Сколько минут проходит с 22:35 до 00:15? Ответь числом.')
            QTest.keyClick(window.input,Qt.Key_Return)
            assert not picker.isEnabled()
            wait(window)
            assert picker.isEnabled() and window.history[-1][1]=='100',window.history[-1]
            start.assert_not_called()
    finally:
        window.close()
    window=Window(folder)
    window.show()
    try:
        wait(window)
        assert window.engine.thinking==window.thinking_picker.currentData()==DEEP
        assert window.engine.model==model
        from luna.control import Control
        local=Control(window)
        assert 'Глубокий' in local.details.toPlainText()
        assert 'thinking выключен' not in local.details.toPlainText()
        local.close()
        start.reset_mock()
        def set_limit():
            dialog=app.activeModalWidget()
            dialog.output.setCurrentText('1024')
            dialog.accept()
        QTimer.singleShot(50,set_limit)
        window.options()
        assert window.engine.output==1024
        start.assert_not_called()
        select(window,AUTO)
    finally:
        window.close()
print('Qt · thinking modes, responsive layout, instant math and persistence OK')
