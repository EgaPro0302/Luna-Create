"""KWin test confined to two disposable child processes. Never send key events."""
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from luna.access import Access
from luna.desktop import DesktopAgent
from luna.engine import Engine

child = """
from PySide6.QtWidgets import QApplication,QLabel
from PySide6.QtCore import QTimer
import sys
app = QApplication([])
label = QLabel('Тест Luna · временное окно')
label.setWindowTitle(sys.argv[1])
label.resize(320,120)
label.show()
QTimer.singleShot(30000,app.quit)
app.exec()
"""


def launch():
    name = 'luna-test-'+secrets.token_hex(8)
    proc = subprocess.Popen([sys.executable,'-c',child,name])
    children.append(proc)
    deadline = monotonic()+6
    while monotonic()<deadline:
        matches = [w for w in windows.list() if w['pid']==proc.pid and name in w['title']]
        if len(matches)==1:
            return matches[0]
        sleep(.1)
    raise RuntimeError('Тестовое окно не появилось')


with TemporaryDirectory() as folder:
    e = Engine(Path(folder))
    e.access = Access(folder)
    e.desktop = DesktopAgent(e)
    windows = e.desktop.windows
    children = []
    try:
        first = launch()
        second = launch()
        assert first['pid']!=second['pid']
        e.access.settings().setValue('control',True)
        approvals = []
        def approve(action,title,details):
            approvals.append(title)
            return first['title'] in title
        e.approve = approve
        def ask(q):
            out = []
            e.answer([],q,[],(1,False),out.append,lambda *_:None,lambda:False)
            print(out,flush=True)
        ask('Переключись на '+first['id'])
        assert windows.active(windows.list())['id']==first['id']
        from unittest.mock import patch
        real_list = windows.list
        def children_only():
            return [w for w in real_list() if w['pid'] in {first['pid'],second['pid']}]
        with patch.object(windows,'list',side_effect=children_only):
            ask('Нажми альт таб')
            assert windows.active(real_list())['id']==second['id']
            ask('Нажми alt + Tab')
            assert windows.active(real_list())['id']==first['id']
        ask('Закрой окно '+first['id'])
        assert len(approvals)==1
        children[0].wait(3)
        assert children[1].poll() is None
        print('KWin focus, confirmation and close verified')
    finally:
        for proc in children:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(5)
        e.close()
