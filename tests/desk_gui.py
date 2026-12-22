"""Interactive project smoke test with disposable data and no model weights."""
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QUrl
from luna.ui import ASSETS, Window
from luna.projects import Board,create
from luna.finder import Finder
from luna.memory import remember
from luna.storage import database
from luna.documents import ranked

app=QApplication([])
app.setStyle('Fusion')
app.setStyleSheet((ASSETS/'style.qss').read_text())
app.setQuitOnLastWindowClosed(False)


def wait(condition):
    deadline=time.monotonic()+8
    while not condition():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<deadline
    app.processEvents()


def shot(widget,name):
    for _ in range(32):
        app.processEvents()
        time.sleep(.01)
    if location:=os.getenv('LUNA_SCREEN_DIR'):
        widget.grab().save(str(Path(location)/name))


with tempfile.TemporaryDirectory() as tmp,patch('luna.engine.Engine.start'):
    root=Path(tmp)
    other=create(root,'Архив музея','Маршруты')
    db=database(other)
    remember(db,'Маршруты ЭКСПЕДИЦИЯ35')
    db.close()
    host=Window(root)
    host.show()
    wait(lambda:not host.job)
    shot(host,'home.png')
    try:
        board=Board(host)
        board.show()
        board.spaces.setCurrentRow(1)
        board.archive_space()
        assert board.spaces.item(1).isHidden()
        board.show_archived.setChecked(True)
        assert not board.spaces.item(1).isHidden()
        board.spaces.setCurrentRow(1)
        board.archive_space()
        board.spaces.setCurrentRow(0)
        board.title.setText('Маршруты')
        board.folder.setText('Экспедиции')
        board.tags.setText('#север #планы')
        board.body.setPlainText('## Северное побережье\n\n- Маяк\n- Порт\n\n[[Логистика]]')
        wait(lambda:board.rows.count()==1)
        key=board.key
        board.body.appendPlainText('Встреча в пятницу')
        board.clear()
        board.title.setText('Логистика')
        board.body.setPlainText('Проверить даты')
        board.store()
        assert board.rows.count()==2
        board.open_key(key)
        assert board.tags.text()=='#север #планы'
        board.tabs.setCurrentIndex(1)
        assert 'Маяк' in board.preview.toPlainText()
        shot(board,'notes.png')
        board.jump(QUrl('note:0'))
        assert board.title.text()=='Логистика'
        board.insert()
        assert 'Проверить даты' in host.input.toPlainText()
        assert host.db.execute('SELECT count(*) FROM revisions WHERE material=?',(key,)).fetchone()[0]==2
        doc = root/'гид.txt'
        doc.write_text('Маршруты по побережью')
        ranked(doc,'побережье',root/'documents.sqlite3')
        finder=Finder(host)
        finder.show()
        finder.query.setText('Маршруты')
        wait(lambda:finder.rows.count()==2)
        finder.all.setChecked(True)
        wait(lambda:finder.rows.count()==4)
        shot(finder,'search.png')
        assert host.folder==root
        finder.close()
        host.input.setPlainText('Создай задачу: проверить погоду')
        host.send()
        assert host.db.execute("SELECT count(*) FROM materials WHERE kind='Задача'").fetchone()[0]==1
        assert not host.job
        print(app.platformName(),'autosave, tags, folder, versions, preview, links, draft and search OK')
    finally:
        host.close()
