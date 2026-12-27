"""Opt-in visible Wayland run. Isolated HOME, synthetic desktop. No model or action stubs.
PYTHONPATH=src:. .venv/bin/python benchmarks/visible24.py --live /absolute/new/test/home
Runs external programs. Use a disposable session. Keep HOME until those programs exit.
"""
import json,os,subprocess,sys,time
from pathlib import Path
from benchmarks.session24 import domains

if len(sys.argv)<3 or sys.argv[1]!='--live':
    raise SystemExit(__doc__)
root=Path(sys.argv[2]).resolve()
root.mkdir(mode=0o700)
desk=root/'Desktop'
desk.mkdir()
cfg=root/'config'
cfg.mkdir()
(cfg/'user-dirs.dirs').write_text('XDG_DESKTOP_DIR="$HOME/Desktop"\n')
os.environ.update(HOME=str(root),XDG_CONFIG_HOME=str(cfg),XDG_CACHE_HOME=str(root/'cache'),
    XDG_DATA_HOME=str(root/'data'),XDG_STATE_HOME=str(root/'state'),MOZ_NO_REMOTE='1',
    QT_QPA_PLATFORM='wayland')
for name in list(os.environ):
    if name.startswith('VSCODE_'):
        del os.environ[name]
from PySide6.QtWidgets import QApplication,QPushButton,QPlainTextEdit
from PySide6.QtCore import QSettings,QTimer,Qt
from PySide6.QtTest import QTest
from luna.ui import Window,ASSETS
from luna.access import Access
from luna.config import build_id,VERSION
from luna.qwen35 import PROFILE
from luna.windows import WindowManager
from benchmarks.tasks24 import OWNER

app=QApplication([])
assert app.platformName()=='wayland'
app.setApplicationName('Luna-Astra-dev24-trial')
app.setDesktopFileName('Luna-Astra')
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
profile=root/'profile'
profile.mkdir()
settings=QSettings(str(profile/'window.ini'),QSettings.IniFormat)
for key,value in [('model',PROFILE),('effects/launch',False),('effects/uiAudio',False),('effects/launchAudio',False)]:
    settings.setValue(key,value)
settings.sync()
access=Access(profile)
access.grant(desk,['list','read'])
prefs=access.settings()
for k,v in [('control',True),('internet','auto'),('prefs/browser','firefox'),('folder',str(desk))]:
    prefs.setValue(k,v)
prefs.sync()
(desk/'Test.zip').mkdir()
(desk/'link.desktop').touch()
for i in range(11):
    (desk/f'archive{i}.{("ZIP","tar.gz")[i%2]}').touch()
w=Window(profile)
assert Path(w.desktop)==desk and build_id() and build_id()[:12] in w.windowTitle()
w.launch()
w.show()
monitor=WindowManager()
children=[]
def pump(seconds):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        app.processEvents()
        time.sleep(.005)
def wait():
    start=time.monotonic()
    while w.job or w.intro:
        pump(.02)
        assert time.monotonic()-start<210
    pump(.13)
def consent():
    dlg=app.activeModalWidget()
    if not dlg or dlg.windowTitle()!='Разрешение Luna':
        return
    body=dlg.findChild(QPlainTextEdit).toPlainText()
    for b in dlg.findChildren(QPushButton):
        if b.text()=='Разрешить' and body.splitlines()[0] in {str(desk/name) for name in ('Проверка Луны 23.txt','Летний лес.txt')}:
            QTest.mouseClick(b,Qt.LeftButton)
            return
    dlg.reject()
timer=QTimer(interval=150)
timer.timeout.connect(consent)
timer.start()
def focus(pid):
    items=monitor.list()
    window=next((x for x in items if x['pid']==pid),None)
    if not window:
        return False
    if not window['active']:
        monitor._query(window['id'])
        pump(.36)
    active=monitor.active(monitor.list())
    return bool(active and active['pid']==pid)
def sequence():
    for name in ('A','B'):
        p=subprocess.Popen([sys.executable,'-c',
            'from PySide6.QtWidgets import QApplication,QLabel; import sys; a=QApplication([]); w=QLabel("Luna dev24 "+sys.argv[1]); w.resize(360,200); w.show(); a.exec()',name])
        children.append(p)
        pump(.8)
        if not focus(p.pid):
            return False
    return focus(os.getpid())
def domain(expected):
    for _ in range(55):
        pump(.4)
        if expected in domains(root):
            return expected
    return None

try:
    cold=w.job.trace if w.job else None
    wait()
    print(json.dumps(dict(build=build_id(),startup=cold.startup if cold else None,version=VERSION,platform=app.platformName())),flush=True)
    more=['Узнай последнюю стабильную версию Krita',
          'Создай на рабочем столе текстовый файл «Летний лес» и напиши туда три факта о деревьях',
          'Новая тема. Почему листья осенью меняют цвет?']
    more.extend([OWNER[4],OWNER[4],OWNER[5]])
    for i,query in enumerate(OWNER+more,1):
        if len(sys.argv)>3 and str(i) not in sys.argv[3:]:
            continue
        if i==13 and len(sys.argv)>3:
            for n in range(20):
                w.input.setPlainText(f'{40+n} + 12')
                QTest.keyClick(w.input,Qt.Key_Return)
                wait()
                assert str(52+n) in w.history[-1][1]
        if i==3 and any(x['app']=='VS Code' for x in monitor.list()):
            print(json.dumps(dict(id=i,skip='preexisting IDE')),flush=True)
            continue
        if i in (5,14,15) and not sequence():
            print(json.dumps(dict(id=i,skip='focus setup')),flush=True)
            continue
        if i==14:
            children[-1].terminate()
            children[-1].wait()
            pump(.3)
        if i==9:
            # Separate browser configuration for a second no-remote instance.
            cfg2=root/'config2'
            cfg2.mkdir()
            os.environ['XDG_CONFIG_HOME']=str(cfg2)
        w.input.setPlainText(query)
        QTest.keyClick(w.input,Qt.Key_Return)
        assert w.job
        trace=w.job.trace
        if i==15:
            pump(.12)
            assert focus(children[0].pid)
        wait()
        response=w.history[-1][1]
        evidence={}
        if i in (1,2,13):
            if os.environ.get('LUNA_REVIEW_SYNTHETIC')=='1':
                print(json.dumps(dict(id=i,answer=response),ensure_ascii=False),file=sys.stderr,flush=True)
            evidence=dict(droplets='кап' in response.lower(),water='вод' in response.lower(),
                          cold=any(x in response.lower() for x in ('мороз','холод','остыв','охлаж')),
                          logic='проверка логики' in response.lower(),length=len(response))
        elif i==3:
            evidence=dict(code_window=any(x['app']=='VS Code' for x in monitor.list()))
        elif i in (4,9):
            evidence=dict(visited=domain('about.gitlab.com' if i==4 else 'www.blender.org'))
        elif i in (5,14,15):
            a=monitor.active(monitor.list())
            evidence=dict(active_B=bool(a and a['pid']==children[-1].pid))
            if i in (14,15):
                expected=os.getpid() if i==14 else children[0].pid
                evidence['retained']=bool(a and a['pid']==expected)
            for child in children:
                child.terminate()
                child.wait()
            children.clear()
        elif i==16:
            from PySide6.QtCore import QPoint
            c=w.view.document().find('Раскрыть весь список')
            assert not c.isNull()
            c.setPosition(c.selectionStart()+3)
            point=w.view.cursorRect(c).center()+QPoint(1,0)
            assert w.view.anchorAt(point)=='expand:files'
            QTest.mouseClick(w.view.viewport(),Qt.LeftButton,pos=point)
            wait()
            expanded=w.history[-1][1]
            evidence=dict(all_names=all(p.name in expanded for p in desk.iterdir() if p.suffix!='.desktop'),
                          shortcut_omitted='link.desktop' not in expanded)
        elif i in (6,7):
            files=[p for p in desk.iterdir() if p.is_file() and p.suffix!='.desktop']
            evidence=dict(count=len(files),reported=f'({len(files)})' in response,
                visible=sum(p.name in response for p in files))
        elif i in (8,11):
            evidence=dict(report=response[:550])
        elif i in (10,12):
            f=desk/('Проверка Луны 23.txt' if i==10 else 'Летний лес.txt')
            rows=f.read_bytes().decode().splitlines() if f.exists() else []
            evidence=dict(lines=len(rows),different=len(set(r.partition('. ')[2] for r in rows)),
                          sizes=[len(r.split()) for r in rows])
        print(json.dumps(dict(id=i,first=trace.ttft,paint=trace.first_paint,final=trace.last_paint,
            calls=trace.calls,queued=trace.queued,intervals=trace.intervals,measured=trace.inference,
            evidence=evidence,reply=response[:175] if i in (3,4,5,6,7,9,10,12,14,15) else None),ensure_ascii=False),flush=True)
        assert w.engine.model==PROFILE
finally:
    for child in children:
        child.terminate()
        child.wait()
    w.close()
    monitor.close()
