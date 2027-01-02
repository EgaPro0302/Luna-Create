"""Use the real editor, Enter and permissions. Isolate external launches and DNS."""
import json,time,tempfile
from pathlib import Path
from unittest.mock import patch,Mock
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QSettings
from PySide6.QtTest import QTest
from luna.config import profiles,public_name
from luna.ui import Window

class Lab(Window):
    allow=True
    def authorize(self,request):
        self.asked.append(request['action'])
        request['allowed']=self.allow
        request['done'].set()

def wait(w):
    end=time.monotonic()+10
    while w.job or w.pending_enter:
        app.processEvents()
        time.sleep(.003)
        assert time.monotonic()<end
    app.processEvents()

def run(model):
    with tempfile.TemporaryDirectory() as tmp, patch('luna.engine.Engine.start') as warm, \
            patch('luna.applications.default_browser',return_value='firefox'), \
            patch('luna.applications.installed',return_value=True), \
            patch('luna.browser.exchange',return_value={'state':'offline'}), \
            patch('luna.web.public_ip'), \
            patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as spawn:
        root=Path(tmp)
        QSettings(str(root/'window.ini'),QSettings.IniFormat).setValue('model',model)
        w=Lab(root)
        w.asked=[]
        w.show()
        wait(w)
        warm.reset_mock()
        w.engine.desktop.controller.stop.wait=Mock()
        w.engine.desktop.windows.list=Mock(side_effect=lambda: [] if not spawn.called else [
            dict(app='firefox',resource='firefox',pid=10,id='1',active=True,title='Test')])
        try:
            for i,text in enumerate(['открой подалуйста браузер','открой вк','открой Vk',
                    'открой в браузере ВКонтакте','не открывай браузер, просто объясни как его открыть',
                    'открой VK']):
                spawn.reset_mock()
                w.asked.clear()
                w.allow=i!=5
                # A separate empty site context for each spelling.
                w.engine.dialogue.forget(w.folder,w.chat)
                w.input.setPlainText(text)
                t=time.monotonic()
                QTest.keyClick(w.input,Qt.Key_Return)
                wait(w)
                assert not warm.called
                assert len(w.asked)==(0 if i==4 else 1)
                if i<4:
                    assert spawn.call_count==1 and spawn.call_args.args==('/usr/bin/firefox',[] if not i else ['https://vk.com/'])
                else:
                    spawn.assert_not_called()
                assert w.engine.outcome==('forbidden' if i==5 else 'waiting' if i in (1,2,3) else 'ok')
                print(json.dumps(dict(profile=public_name(model),query=text,model_calls=warm.call_count,
                      approved=w.allow and bool(w.asked),requests=spawn.call_count,outcome=w.engine.outcome,
                      ms=round((time.monotonic()-t)*1000,1)),ensure_ascii=False),flush=True)
        finally:
            w.close()

if __name__=='__main__':
    app=QApplication([])
    app.setQuitOnLastWindowClosed(False)
    for model in profiles():
        run(model)
