"""Visible KDE integration with VS Code open. Uses isolated chat and explicit test grants."""
import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic,sleep

from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS
from luna.access import Access

parser = argparse.ArgumentParser()
parser.add_argument('--saved-screen',action='store_true',help='Use and rotate the current Luna screen token')
parser.add_argument('--switch',action='store_true',help='Test KWin activation without screen capture')
parser.add_argument('--alt-tab',action='store_true',help='Switch once via KWin without keyboard input')
args = parser.parse_args()
app = QApplication([])
app.setApplicationName('Luna')
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp:
    w = Window(Path(tmp))
    engine = w.engine
    agent = engine.desktop
    wm = agent.windows
    if args.saved_screen:
        engine.screen.access = Access(Path.home()/'.local/share/Luna')
    engine.access.grant(agent.inventory.root,['list'])
    engine.access.settings().setValue('control',True)
    w.show()

    def wait():
        start = monotonic()
        while w.job or monotonic()-start<.5:
            app.processEvents()
            sleep(.01)
            assert monotonic()-start<240
        assert not w.notice.text(), w.notice.text()

    def ask(q):
        start = monotonic()
        w.input.setPlainText(q)
        w.send()
        wait()
        role,text,source = w.history[-1]
        print(q,round(monotonic()-start,2),source,len(text),flush=True)
        assert role=='assistant' and text
        return text

    try:
        wait()
        items = wm.list()
        target = wm.match(items,'VS Code')
        origin = wm.active(items)
        assert origin and origin['pid']==os.getpid(), 'Activate the Luna test window first'
        if args.switch:
            ask('Переключись в VS Code')
            assert wm.active(wm.list())['id']==target['id']
        elif args.alt_tab:
            ask('Нажми Alt+Tab')
            assert wm.active(wm.list())['id']!=origin['id']
        else:
            text = ask('Посмотри, что у меня на рабочем столе')
            assert engine.screen.source==1 and 'На мониторе ·' in text
            assert 'Файловая система' in text and 'Окна KWin' in text
            worker = engine.screen.worker
            frame = engine.screen.previous
            result = ask('Посмотри, что у меня в VS Code')
            assert 'Активное окно' in result and wm.active(wm.list())['id']==target['id']
            assert worker is engine.screen.worker and frame[1]!=engine.screen.previous[1]
            print('Recognized test text',any(s in result.lower() for s in ('orion','ready','luna desktop test')))
        ask('Вернись назад')
        assert wm.active(wm.list())['id']==origin['id']
        ask('Останови управление')
        assert not engine.access.settings().value('control',True,type=bool)
        print('Focus restored and control revoked')
    finally:
        w.close()
