"""Cancel indexing, immediately retry, simulate loss of the test server, recover."""
from pathlib import Path
import tempfile,time,sqlite3

from PySide6.QtWidgets import QApplication
from luna.ui import ASSETS,Window
from luna.text_index import MAX_BYTES

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait(cond=lambda:not w.job):
    t=time.monotonic()
    while not cond():
        app.processEvents()
        assert time.monotonic()-t<80
        time.sleep(.01)
    app.processEvents()


with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    book=p/'full.txt'
    with book.open('wb') as f:
        for i in range(64):
            unit=('Отчёт за смену %02d. Данные приняты.\n'%i).encode()
            f.write((unit*((1024**2)//len(unit)+1))[:1024**2-len(unit)]+b' '*len(unit))
    assert book.stat().st_size==MAX_BYTES
    w=Window(p)
    w.show()
    try:
        wait()
        initial = w.engine.process
        w.set_files([str(book)])
        w.input.setPlainText('О чём эта книга?')
        w.send()
        wait(lambda:w.states.get(str(book))=='Чтение…')
        wait_start=time.monotonic()
        wait(lambda:time.monotonic()-wait_start>.4)
        assert w.job
        t=time.monotonic()
        w.action()
        wait()
        assert w.engine.process is initial and initial.poll() is None
        print('index cancel',round(time.monotonic()-t,3),w.notice.text(),flush=True)
        db=sqlite3.connect(p/'documents.sqlite3')
        assert db.execute('pragma quick_check').fetchone()==('ok',)
        assert db.execute('SELECT COUNT(*) FROM books').fetchone()[0]==0
        db.close()
        w.set_files([])
        w.create()
        w.input.setPlainText('Напиши развёрнутую историю о путешествии на поезде.')
        w.send()
        wait(lambda:len(w.partial)>30 or w.job is None)
        print('Partial characters',len(w.partial))
        assert w.job and len(w.partial)>30
        child=w.engine.process
        # Only the subprocess owned by this disposable application instance.
        child.kill()
        wait()
        print('unexpected exit',w.notice.text(),w.history[-1][1][-16:],flush=True)
        assert w.notice.text() and w.history[-1][1].endswith('[Ответ прерван]')
        w.input.setPlainText('Как тебя зовут?')
        w.send()
        wait()
        assert not w.notice.text() and w.history[-1][1]=='Я Luna.'
        assert w.engine.process is child and child.poll() is not None
        w.input.setPlainText('Назови столицу Франции одним словом.')
        w.send()
        wait()
        print('recovery',w.history[-1],flush=True)
        assert not w.notice.text() and w.engine.process.pid!=child.pid and w.history[-1][0]=='assistant'
    finally:
        w.close()
        wait()
