import os,time,json,tempfile
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QSettings
from PySide6.QtTest import QTest
from luna.config import MODEL,VERSION
from luna.ui import Window
from luna.access import Access
from luna.applications import default_browser
class LiveWindow(Window):
    def authorize(self,request):
        request["done"].set() # no extra grants on the real desktop

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
def wait(limit):
    start=time.monotonic()
    while w.job or w.intro or w.pending_enter:
        app.processEvents()
        time.sleep(.005)
        if time.monotonic()-start>limit and w.job and w.job.args and not w.job.cancelled:w.action()
        assert time.monotonic()-start<limit+15
    app.processEvents()
    return round(time.monotonic()-start,3)
def observe():
    rows=w.engine.desktop.windows.list()
    return {'firefox':sum('firefox' in i['app'].lower() for i in rows),'active_firefox':any('firefox' in i['app'].lower() and i['active'] for i in rows),'bridge':(Path(os.environ['XDG_RUNTIME_DIR'])/'luna-astra-v1.sock').is_socket()}
with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)
    QSettings(str(path/'window.ini'),QSettings.IniFormat).setValue('model',MODEL)
    access=Access(path); access.settings().setValue('control',True)
    access.settings().setValue('internet','auto')
    start=time.monotonic()
    w=LiveWindow(path)
    w.effects['launch']=False
    w.show()
    wait(40)
    print(VERSION,default_browser(),observe(),round(time.monotonic()-start,3),flush=True)
    for q in ['открой браузер','найди ВК и зайди по первой ссылке','теперь сделай вкладку активной','вернись на предыдущую','открой через фаер фокс','открой через Chromium']:
        w.input.setPlainText(q)
        QTest.keyClick(w.input,Qt.Key_Return)
        elapsed=wait(22)
        print(json.dumps([q,elapsed,w.engine.outcome,observe(),w.history[-1][2][:55],w.history[-1][1][:130] if VERSION.endswith('dev26') and 'файл' not in w.history[-1][2].lower() else ''],ensure_ascii=False),flush=True)
    w.close()
