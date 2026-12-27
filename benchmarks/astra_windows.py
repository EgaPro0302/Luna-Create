"""KDE opt-in. Test processes have isolated profiles and sessions."""
import os, signal, subprocess, tempfile, time
from pathlib import Path
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from luna.ui import Window
from luna.task_state import Checkpoint, SUCCESS

assert os.getenv('ASTRA_KWIN_TEST')=='1'
app=QApplication([])
with tempfile.TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    root=Path(tmp)
    w=Window(root)
    w.show()
    wm=w.engine.desktop.windows
    actual=wm.list
    groups=[]
    children=[]
    def windows():
        result=[]
        for item in actual():
            try:
                if item['pid']>1 and os.getsid(item['pid']) in groups:
                    result.append(item)
            except OSError:
                pass
        return result
    def launch(binary,args):
        assert binary in ['/usr/bin/firefox','/usr/bin/code'] and not args
        args=(['--no-remote','--profile',tmp,'about:blank'] if binary.endswith('firefox')
              else ['--user-data-dir='+tmp+'/user','--extensions-dir='+tmp+'/ext','--disable-extensions','--new-window'])
        env=dict(os.environ,HOME=tmp,XDG_CONFIG_HOME=tmp+'/cfg',XDG_CACHE_HOME=tmp+'/cache',
                 XDG_DATA_HOME=tmp+'/data',MOZ_NO_REMOTE='1',MOZ_CRASHREPORTER_DISABLE='1')
        env.pop('VSCODE_IPC_HOOK_CLI',None)
        if binary.endswith('code'):
            binary='/usr/share/code/code'
        proc=subprocess.Popen([binary,*args],env=env,start_new_session=True,
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        groups.append(proc.pid)
        children.append(proc)
        return True,proc.pid
    def pump():
        deadline=time.monotonic()+35
        while w.job:
            app.processEvents()
            time.sleep(.005)
            assert time.monotonic()<deadline
        app.processEvents()
    try:
        pump()
        w.engine.access.settings().setValue('control',True)
        wm.list=windows
        w.input.setPlainText('Лун, запусти мне виэскод и Fire Фокс, потом в браузере найди пять источников по теме и открой второй')
        with patch('PySide6.QtCore.QProcess.startDetached',side_effect=launch),patch.object(w.engine,'_answer',side_effect=AssertionError):
            QTest.keyClick(w.input,Qt.Key_Return)
            pump()
        print(w.history[-1],flush=True)
        state=Checkpoint(w.engine,w.chat,'astra').data
        print(state,flush=True)
        print([i['app'] for i in windows()],flush=True)
        assert len(groups)==len(state['steps'])==2 and all(s['outcome']==SUCCESS for s in state['steps'])
        assert 'тему' in w.view.toPlainText()
    finally:
        for group in groups:
            try: os.killpg(group,signal.SIGTERM)
            except ProcessLookupError: pass
        for proc in children:
            try: proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL)
                proc.wait(timeout=5)
        w.close()
