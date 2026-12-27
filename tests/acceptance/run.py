"""Isolated UI boundary, fixtures generated independently of the application's sorter."""
import json,sys,resource,time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from luna.ui import Window

app=QApplication([])
assert app.platformName()=='offscreen'
app.setQuitOnLastWindowClosed(False)
out=[]
def wait():
    start=time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.002)
        assert time.monotonic()-start<20
    app.processEvents()

def ask(case,q,expected,exact=False):
    w.input.setPlainText(q)
    start=time.monotonic()
    QTest.keyClick(w.input,Qt.Key_Return)
    wait()
    elapsed=(time.monotonic()-start)*1000
    role,answer,source=w.history[-1]
    passed=(answer==expected if exact else expected in answer) and role=='assistant'
    out.append(dict(id=f'n{n:03}-{case}',scenario=q,precondition=f'{n} files + folder + hidden + link',
                    forbidden=['model','network','portal','launch'],expected=expected,observed=answer,
                    ok=passed,source=source,profile='Qt offscreen, no weights',elapsed_ms=round(elapsed,2),
                    peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))

for n in (0,5,6,7,13,40,200):
    with TemporaryDirectory() as t,patch('luna.engine.Engine.start'):
        p=Path(t)
        desk=p/'Данные проверки'
        desk.mkdir()
        (desk/'Project 90 Day').mkdir()
        (desk/'.private').touch()
        (desk/'link').symlink_to(desk/'.private')
        names=['номер'+str(i)+'.txt' for i in range(1,n+1)]
        for name in reversed(names):
            (desk/name).touch()
        w=Window(p)
        w.show()
        wait()
        try:
            e=w.engine
            e.tool_root=str(desk)
            e.desktop.inventory.root=desk
            e.access.grant(desk,['list'])
            with patch.object(e,'start',side_effect=AssertionError),patch.object(e.screen,'collect',side_effect=AssertionError),patch('socket.getaddrinfo',side_effect=AssertionError),patch.object(e.desktop.controller,'launch',side_effect=AssertionError):
                ask('count','Сколько файлов на рабочем столе?',str(n),True)
                ask('all','Покажи все файлы на рабочем столе','\n'.join(names) if n else 'Совпадений нет.',True)
                if n:
                    ask('rank','Седьмой из них',names[6] if n>=7 else 'нет такого номера')
                if n>=7:
                    (desk/'номер1.txt').rename(desk/'номер999.txt')
                    ask('refresh','А сейчас?',names[7] if n>=8 else 'номер999.txt',True)
                    ask('folder','А разве там не папка Project 90 Day?','Project 90 Day — папка')
                w.create()
                ask('isolation','А сейчас?','Какой список')
        finally:w.close()
Path(sys.argv[1]).write_text(json.dumps(out,ensure_ascii=False,indent=1)+'\n')
print(sum(r['ok'] for r in out),len(out),[(r['id'],r['observed'][:80]) for r in out if not r['ok']])
assert all(r['ok'] for r in out)
