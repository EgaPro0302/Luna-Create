"""Real Wayland Firefox and QTest Enter. Do not select or close a user's window."""
from pathlib import Path
import tempfile,time,os,subprocess
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt
from luna.ui import Window

class Lab(Window):
    asked=0
    def authorize(self,request):
        self.asked+=1
        request['allowed']=request['action']=='Управление компьютером' and 'Переключение' in request['path'] and 'firefox' in request['path'].lower()
        request['done'].set()

def wait(test,timeout=15):
    end=time.monotonic()+timeout
    while not test():
        app.processEvents()
        time.sleep(.025)
        if time.monotonic()>end:
            raise TimeoutError
    app.processEvents()

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
with tempfile.TemporaryDirectory() as path,patch('luna.engine.Engine.start') as warm, \
        patch('PySide6.QtCore.QProcess.startDetached',side_effect=AssertionError('not the isolated Firefox')):
    root=Path(path)
    profile=root/'profile'
    profile.mkdir()
    (profile/'user.js').write_text('user_pref("browser.shell.checkDefaultBrowser",false);\n'
        'user_pref("browser.startup.firstrunSkipsHomepage",true);\n'
        'user_pref("browser.aboutwelcome.enabled",false);\n'
        'user_pref("browser.startup.homepage_override.mstone","ignore");\n')
    w=Lab(root)
    w.show()
    wait(lambda:not w.job)
    warm.reset_mock()
    windows=w.engine.desktop.windows
    actual=windows.list
    child=subprocess.Popen(['/usr/lib64/firefox/firefox','--offline','--no-remote','--profile',str(profile),'about:blank'],
              env=dict(os.environ,HOME=path,MOZ_ENABLE_WAYLAND='1'),
              stdout=subprocess.DEVNULL,stderr=None)
    try:
        windows.list=lambda:[i for i in actual() if i['pid'] in (child.pid,os.getpid())]
        wait(lambda:any(i['pid']==child.pid and 'firefox' in i['app'].lower() for i in windows.list()))
        w.raise_()
        w.activateWindow()
        wait(lambda:any(i['pid']==os.getpid() and i['active'] for i in windows.list()))
        w.input.setPlainText('открой подалуйста браузер')
        t=time.monotonic()
        QTest.keyClick(w.input,Qt.Key_Return)
        wait(lambda:not w.job)
        assert not warm.called and w.asked==1 and w.engine.outcome=='ok', (warm.call_count,w.asked,w.engine.outcome)
        assert any(i['pid']==child.pid and i['active'] for i in actual())
        print('PASS Qt Enter -> one consent -> isolated Firefox PID active in KWin, no model',round(time.monotonic()-t,3))
    finally:
        w.close()
        child.terminate()
        try:
            child.wait(timeout=8)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
