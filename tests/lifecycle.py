"""Real Wayland window, launcher, repeated requests and interrupted shutdown."""
import os
from pathlib import Path
import subprocess
import tempfile
import time
from PySide6.QtWidgets import QApplication
from luna.ui import ASSETS,Window
from luna.instance import Instance


def until(predicate,timeout=60):
    deadline = time.monotonic()+timeout
    while not predicate():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<deadline
    app.processEvents()


def rss(pid):
    return int(next(line.split()[1] for line in Path(f'/proc/{pid}/status').read_text().splitlines()
                    if line.startswith('VmRSS:')))


app = QApplication([])
app.setQuitOnLastWindowClosed(False)
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
print('Platform',app.platformName(),flush=True)
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)/'Luna'
    root.mkdir()
    owner = Instance(root)
    assert owner.acquire()
    start = time.monotonic()
    w = Window(root)
    owner.bind(w)
    w.show()
    try:
        until(lambda:not w.job)
        assert not w.notice.text()
        server = w.engine.process
        print('start',round(time.monotonic()-start,2),'RSS KiB UI, model',rss(os.getpid()),rss(server.pid),flush=True)
        other = subprocess.Popen(['./run.sh'],env=dict(os.environ,XDG_DATA_HOME=temp))
        try:
            until(lambda:other.poll() is not None,5)
            assert other.returncode==0 and w.engine.process is server
        finally:
            if other.poll() is None:
                other.terminate()
                other.wait()
        for i in range(3):
            w.input.setPlainText(f'Сколько будет {i+1} плюс один? Ответь цифрой.')
            w.send()
            until(lambda:not w.job)
            assert not w.notice.text() and w.history[-1][0]=='assistant'
            assert w.engine.process is server and server.poll() is None
            print('turn',i+1,w.history[-1][1][:80],rss(os.getpid()),rss(server.pid),flush=True)
        w.input.setPlainText('Напиши длинную сказку о путешествии по лесу.')
        w.send()
        until(lambda:len(w.partial)>60 and w.partial[:25] in w.view.toPlainText())
        assert w.job
        start = time.monotonic()
        w.action()
        until(lambda:not w.job,5)
        assert server.poll() is not None and 'остановлен' in w.notice.text()
        assert w.history[-1][1].endswith('[Ответ прерван]')
        print('stream stop',round(time.monotonic()-start,3),flush=True)
        w.input.setPlainText('Привет! Ответь кратко.')
        w.send()
        until(lambda:not w.job)
        assert w.history[-1][0]=='assistant' and not w.notice.text()
        print('recovered',w.history[-1][1][:100],flush=True)
    finally:
        w.close()
        until(lambda:not w.job,10)
        owner.close()
    assert w.engine.process.poll() is not None
    assert not Path(w.engine.sock).exists()
    retry = Instance(root)
    assert retry.acquire()
    retry.close()
    print('Lifecycle OK')
