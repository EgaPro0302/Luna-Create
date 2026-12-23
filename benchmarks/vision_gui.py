"""Manual KDE test. Visible temporary chat. Doesn't print pixels, titles, file names or answers."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import argparse
from PySide6.QtWidgets import QApplication
from luna.ui import Window,ASSETS
from luna.access import Access

parser = argparse.ArgumentParser()
parser.add_argument('--saved-screen',action='store_true',help='Use and rotate Luna screen grant')
args = parser.parse_args()
app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
with TemporaryDirectory() as tmp:
    w = Window(Path(tmp))
    w.show()
    e = w.engine
    e.access.grant(e.desktop.inventory.root,['list'])
    if args.saved_screen:
        e.screen.access = Access(Path.home()/'.local/share/Luna')
    def wait():
        t = previous = time.monotonic()
        first = None
        gaps = []
        while w.job:
            app.processEvents()
            now = time.monotonic()
            gaps.append(now-previous)
            previous = now
            if first is None and w.partial:
                first = now-t
            assert now-t<180
            time.sleep(.005)
        assert not w.notice.text(),w.notice.text()
        print('total_s',round(now-t,2),'first_s',round(first or now-t,2),
              'max_gap_ms',round(max(gaps)*1000,1),flush=True)
    try:
        wait()
        for i,q in enumerate(['Что у меня на рабочем столе?','Что изменилось?']):
            w.input.setPlainText(q)
            w.send()
            wait()
            assert w.history[-1][0]=='assistant'
            if i:
                assert process is e.vision.process and worker is e.screen.worker
            else:
                assert 'На мониторе ·' in w.history[-1][1] and 'Окна KWin' in w.history[-1][1]
                process,worker = e.vision.process,e.screen.worker
        print(e.resources.summary(),flush=True)
    finally:
        w.close()
