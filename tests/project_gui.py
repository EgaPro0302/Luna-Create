from pathlib import Path
import tempfile,time
from unittest.mock import patch
from PySide6.QtWidgets import QApplication,QFileDialog,QInputDialog
from luna.ui import Window,ASSETS
from luna.projects import Board,create,switch
from luna.memory import remember,recall

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)

def wait():
    start=time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<70
    app.processEvents()


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    a=create(root,'Работа','План выпуска')
    b=create(root,'Учёба','Подготовка к экзамену')
    w=Window(root)
    w.show()
    try:
        wait()
        switch(w,a)
        remember(w.db,'Проект ФЕНИКС987')
        w.input.setPlainText('Сколько будет два плюс два?')
        w.send()
        wait()
        assert '4' in w.history[-1][1]
        board=Board(w)
        board.show()
        app.processEvents()
        board.from_answer()
        board.store()
        board.kind.setCurrentIndex(1)
        board.title.setText('Билет')
        board.due.setText('Май')
        board.store()
        assert board.rows.count()==2
        board.search.setText('Билет')
        assert board.rows.count()==1
        board.rows.setCurrentRow(0)
        dest=root/'note.md'
        with patch.object(QFileDialog,'getSaveFileName',return_value=(str(dest),'md')):
            board.write()
        assert 'Билет' in dest.read_text()
        board.close()
        key=w.chat
        with patch.object(QInputDialog,'getMultiLineText',return_value=('Сколько будет три плюс два?',True)):
            w.branch(next(iter(w.actions)),False)
        wait()
        assert w.chat!=key and len(w.history)==2 and '5' in w.history[-1][1]
        switch(w,b)
        assert not w.history and not recall(b/'history.sqlite3',1,'ФЕНИКС987')
        assert not w.db.execute('SELECT * FROM materials').fetchall()
        w.input.setPlainText('черновик')
        switch(w,a)
        assert recall(a/'history.sqlite3',1,'ФЕНИКС987')
        assert w.db.execute('SELECT count(*) FROM materials').fetchone()[0]==2
        w.close()
        w=Window(root)
        w.show()
        wait()
        assert w.folder==a and w.history
        switch(w,b)
        assert w.input.toPlainText()=='черновик'
        print('Project isolation, notes, tasks, exports, branches and restore OK')
    finally:
        w.close()
        wait()
