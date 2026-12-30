"""A real Qt Enter must preempt idle work and run once, with no draft lost."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest.mock import patch
from PySide6.QtCore import QSettings,Qt
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from luna.qwen35 import PROFILE
from luna.ui import Window

app=QApplication([])
app.setQuitOnLastWindowClosed(False)


def pump(done):
    until=monotonic()+7
    while not done():
        QTest.qWait(5)
        assert monotonic()<until


with TemporaryDirectory() as tmp:
    root=Path(tmp)
    prefs=QSettings(str(root/'window.ini'),QSettings.IniFormat)
    prefs.setValue('model',PROFILE)
    prefs.setValue('effects/launch',False)
    prefs.sync()
    entered=Event()
    released=Event()
    stopped=Event()
    calls=[]
    def warmup(e,mode,waiting):
        assert mode=='idle'
        entered.set()
        assert stopped.wait(5) and waiting()
        released.set()
        return dict(state='yielded')
    def answer(e,history,text,paths,scope,emit,*args,**kwargs):
        assert released.is_set() and not history and not paths
        assert (scope[3] or scope[4])==PROFILE
        calls.append(text)
        e.outcome='ok'
        e.recent=()
        e.receipt=None
        e.evidence=None
        emit('Готово')
        return ''
    with patch('luna.ui.available_models',return_value=[PROFILE]),patch('luna.engine.Engine.start'), \
         patch('luna.engine.Engine.cancel_request',side_effect=stopped.set), \
         patch('luna.prefix_lab.prepare',side_effect=warmup),patch('luna.engine.Engine.answer',answer):
        w=Window(root)
        w.show()
        try:
            pump(entered.is_set)
            text='Объясни свойства света'
            w.input.setPlainText(text)
            QTest.keyClick(w.input,Qt.Key_Return)
            pump(lambda:not w.job and not w.pending_enter)
            assert calls==[text] and w.history[-1][1]=='Готово'
            assert w.history[-2][1]==text and not w.input.toPlainText()
            assert not w.notice.text(),w.notice.text()
            print('Qt · Enter during public prompt preparation OK')
        finally:
            stopped.set()
            w.close()
