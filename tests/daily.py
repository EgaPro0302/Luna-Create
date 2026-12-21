"""Real UI + model, disposable profile, generated books."""
import tempfile,time
from pathlib import Path
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtCore import QTimer,Qt,QMimeData,QUrl,QPointF
from PySide6.QtGui import QDropEvent
from luna.ui import Window, ASSETS
from luna.dialogs import Files
from books import create

app = QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)
Path('screenshots').mkdir(exist_ok=True)


def wait():
    start = time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<180
    app.processEvents()


def ask(question,*answers):
    w.input.setPlainText(question)
    w.go.click()
    wait()
    print(question,w.history[-1],w.notice.text(),flush=True)
    role,text,source = w.history[-1]
    assert role=='assistant' and not w.notice.text()
    assert all(s.lower() in text.lower().replace(' ','') for s in answers)
    return source


def attach(path):
    def pick():
        panel = app.activeModalWidget()
        assert isinstance(panel,Files)
        panel.reset()
        panel.add(path,True)
        panel.apply()
    QTimer.singleShot(60,pick)
    w.add.click()
    assert w.paths()==[str(path)] and w.tray.count()==1


with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    short,special,book,spread = create(root)
    w = Window(root)
    w.show()
    try:
        wait()
        ask('Привет! Как тебя зовут?','Luna')
        w.input.setPlainText('Запомни: Мой любимый цвет — бирюзовый.')
        w.send()
        attach(short)
        source = ask('Луна, внимательно изучи этот файл и расскажи, о чём он.','библиотек')
        assert 'project.txt' in source and 'Анна' in w.engine.excerpts
        ask('Кто координатор проекта?','Соколов')
        ask('Назови мой любимый цвет из памяти и бюджет проекта из файла.','бирюзов','73000')
        w.grab().save('screenshots/document.png')
        key = w.chat
        w.input.setPlainText('черновик')
        w.create()
        assert not w.paths() and not w.input.toPlainText()
        w.list.setCurrentRow(1)
        assert w.chat==key and w.input.toPlainText()=='черновик' and w.paths()==[str(short)]
        w.find.setText('Соколова')
        w.filter_chats()
        assert w.list.item(0).isHidden() and not w.list.item(1).isHidden()
        w.next_match()
        assert 'соколова' in w.view.textCursor().selectedText().casefold()
        w.find.clear()
        w.close()
        app.processEvents()
        w = Window(root)
        w.show()
        wait()
        assert w.chat==key and w.paths()==[str(short)] and len(w.history)==8
        assert w.db.execute('select count(*) from facts').fetchone()[0]==1
        w.tray.itemWidget(w.tray.item(0)).findChild(QPushButton).click()
        assert not w.paths()
        w.create()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(book))])
        event = QDropEvent(QPointF(100,100),Qt.CopyAction,mime,Qt.LeftButton,Qt.NoModifier)
        w.dropEvent(event)
        assert event.isAccepted() and w.paths()==[str(book)]
        ask('Какой стартовый пароль у экспедиции?','сапфир')
        ask('Какой минерал обнаружили на перевале?','азурит')
        ask('Какой код тайника указан в конце книги?','8462')
        w.grab().save('screenshots/book.png')
        book.unlink()
        w.input.setPlainText('Проверь снова')
        w.send()
        wait()
        assert 'не найден' in w.notice.text()
        w.set_files([])
        w.input.setPlainText('Напиши очень длинную историю')
        w.send()
        QTimer.singleShot(250,w.close)
        wait()
        assert not w.isVisible() and w.engine.process.poll() is not None
        print('Daily scenario OK')
    finally:
        if w.isVisible():
            w.close()
            app.processEvents()
