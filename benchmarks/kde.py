"""Manual, visible Wayland test. Two owned windows, monitor in RAM only, no typing."""
import os
from pathlib import Path
import time
import tempfile
import threading
import argparse
from PySide6.QtWidgets import QApplication,QLabel
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.engine import Engine
from luna.windows import WindowManager, DesktopController
from perf import measure

parser = argparse.ArgumentParser()
parser.add_argument('--saved-screen',action='store_true',help='Use and rotate existing Luna monitor grant')
opts = parser.parse_args()
app = QApplication([])
windows = []
for i,color in enumerate(('navy','darkgreen')):
    label = QLabel('   Luna · Проверка монитора и переключения окон')
    label.setStyleSheet('background:'+color+';color:white;font-size:26px')
    label.setWindowTitle('Luna benchmark '+str(i))
    label.resize(900,600)
    label.show()
    windows.append(label)
done = []

def run():
    time.sleep(1)
    with tempfile.TemporaryDirectory() as tmp:
        e = Engine(Path(tmp))
        e.access = Access(tmp)
        e.access.settings().setValue('control',True)
        wm = WindowManager()
        controller = DesktopController(e,wm)
        access = Access(Path.home()/'.local/share/Luna') if opts.saved_screen else e.access
        manager = e.screen = ScreenCaptureManager(access)
        try:
            def grab():
                return manager.collect(1,lambda:False)[0]
            measure('connect',grab)
            assert manager.source==1
            def idle():
                # Live process CPU, excluding unrelated compositor and benchmark sampler.
                children = set()
                for f in Path('/proc/self/task').glob('*/children'):
                    try:
                        children.update(f.read_text().split())
                    except OSError:
                        pass
                def ticks():
                    return sum(sum(map(int,Path('/proc',p,'stat').read_text().split()[13:15])) for p in children)
                start = ticks()
                time.sleep(8)
                return dict(capture_cpu=round((ticks()-start)*100/8/os.sysconf('SC_CLK_TCK'),2))
            measure('idle-8s',idle)
            measure('frame',grab,6)
            def toggle():
                items = [w for w in wm.list() if w['pid']==os.getpid() and w['title'].startswith('Luna benchmark')]
                assert len(items)==2 and wm.active(items)
                controller.activate(next(w for w in items if not w['active']),lambda:False)
            measure('switch',toggle,4)
            done.append(True)
        finally:
            controller.revoke()
            e.close()
            if hasattr(wm,'close'):
                wm.close()

worker = threading.Thread(target=run)
worker.start()
gaps = []
while worker.is_alive():
    start = time.monotonic()
    app.processEvents()
    time.sleep(.01)
    gaps.append(time.monotonic()-start)
worker.join()
print('max GUI interval ms',round(1000*max(gaps),1))
assert done
