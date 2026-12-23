"""Read-only workspace search. Never open or migrate another profile on a keystroke."""
from contextlib import closing
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt, QTimer, QThread
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
                               QListWidget,QListWidgetItem,QCheckBox)
from .projects import projects, switch, Board
from .dialogs import Memory
from .library import Library


def matches(folder, name, desc, query, stop):
    needle = query.casefold()
    seen = set()

    def hit(kind,key,text):
        if (kind,key) in seen:
            return
        pos = text.casefold().find(needle)
        if pos<0:
            return
        seen.add((kind,key))
        preview = ' '.join(text[max(0,pos-35):pos+110].split())
        yield folder,name,kind,key,preview

    yield from hit('Проект',None,name+' '+desc)
    for file in ('history','documents'):
        path = folder/(file+'.sqlite3')
        if not path.is_file():
            continue
        with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True,timeout=.3)) as db:
            db.set_progress_handler(lambda:int(stop()),2000)
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            join = ' LEFT JOIN organization ON material=materials.id' if 'organization' in tables else ''
            metadata = ',folder,tags' if join else ''
            sources = [
                ('chats','Чат','SELECT id,title FROM chats'),
                ('messages','Чат','SELECT chat,body FROM messages ORDER BY id DESC'),
                ('materials','Материал','SELECT materials.id,kind,title,body,due'+metadata+' FROM materials'+join),
                ('facts','Память','SELECT id,category,body FROM facts'),
                ('catalog','Документ','SELECT path,path,collection,category FROM catalog'),
                ('passages','Документ','SELECT path,stamp,path,body FROM passages JOIN books ON books.id=book'),
                ('docs','Документ','SELECT path,stamp,path,chunks FROM docs')]
            valid = {}
            for table,kind,sql in sources:
                if table not in tables:
                    continue
                for key,*fields in db.execute(sql):
                    if stop():
                        return
                    if table in ('passages','docs'):
                        version = fields.pop(0)
                        if key not in valid:
                            if table=='passages':
                                from .text_index import stamp
                            else:
                                from .documents import stamp
                            try:
                                valid[key] = stamp(Path(key))==version
                            except (OSError,ValueError):
                                valid[key] = False
                        if not valid[key]:
                            continue
                    category = fields[0] if kind=='Материал' else kind
                    yield from hit(category,key,' '.join(str(f or '') for f in fields))


class Lookup(QThread):
    def __init__(self,parent,query):
        super().__init__(parent)
        self.root = parent.parent().root
        self.scope = None if parent.all.isChecked() else parent.parent().folder
        self.query = query
        self.results = []
        self.errors = 0

    def run(self):
        for folder,name,desc in projects(self.root):
            if self.scope and self.scope!=folder:
                continue
            try:
                for result in matches(folder,name,desc,self.query,self.isInterruptionRequested):
                    self.results.append(result)
                    if len(self.results)>=200 or self.isInterruptionRequested():
                        return
            except (OSError,sqlite3.Error):
                self.errors += 1
            if self.isInterruptionRequested():
                return


class Finder(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Luna · Поиск')
        self.resize(790,560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26,24,26,22)
        top = QHBoxLayout()
        layout.addLayout(top)
        top.addWidget(QLabel('Поиск',objectName='brand'))
        top.addStretch()
        self.all = QCheckBox('Все проекты')
        top.addWidget(self.all)
        self.query = QLineEdit(placeholderText='Проекты, диалоги, заметки, задачи, файлы и память')
        self.query.setClearButtonEnabled(True)
        layout.addWidget(self.query)
        self.status = QLabel('Поиск в текущем пространстве и его индексах',objectName='hint')
        layout.addWidget(self.status)
        self.rows = QListWidget()
        self.rows.setWordWrap(True)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.rows)
        self.selection = self.job = None
        self.pending = False
        self.timer = QTimer(self,singleShot=True,interval=220)
        self.timer.timeout.connect(self.start)
        self.query.textChanged.connect(self.update_query)
        self.all.toggled.connect(self.update_query)
        self.rows.itemDoubleClicked.connect(self.pick)
        self.query.returnPressed.connect(self.pick)
        self.query.setFocus()

    def update_query(self):
        self.rows.clear()
        if self.job:
            self.job.requestInterruption()
        self.timer.start()

    def start(self):
        if self.job:
            self.pending = True
            return
        q = self.query.text().strip()
        if not q:
            self.status.setText('Введи текст для поиска')
            return
        self.status.setText('Ищу…')
        self.job = Lookup(self,q)
        self.job.finished.connect(self.finish)
        self.job.start()

    def finish(self):
        job,self.job = self.job,None
        job.deleteLater()
        if hasattr(self,'exit_result'):
            super().done(self.exit_result)
            return
        if self.pending:
            self.pending = False
            self.start()
            return
        if job.isInterruptionRequested() or job.query!=self.query.text().strip() or self.timer.isActive():
            return
        for result in sorted(job.results,key=lambda r:(r[2],r[1])):
            folder,name,kind,key,preview=result
            item = QListWidgetItem(f'{kind}    /    {name}\n{preview}')
            item.setData(Qt.UserRole,result)
            self.rows.addItem(item)
        self.rows.setCurrentRow(0)
        self.status.setText(f'Результаты · {len(job.results)}{chr(43) if len(job.results)==200 else ''}    /    Enter — открыть'
                            +(f'   ·   Недоступно пространств {job.errors}' if job.errors else ''))

    def pick(self,*args):
        if item:=self.rows.currentItem():
            self.selection = item.data(Qt.UserRole)
            self.accept()

    def done(self,result):
        self.timer.stop()
        self.pending = False
        if self.job:
            self.job.requestInterruption()
            self.exit_result = result
            self.setEnabled(False)
            return
        super().done(result)


def open_result(host,selection,query):
    folder,_,kind,key,_ = selection
    switch(host,folder)
    if kind=='Чат':
        host.find.clear()
        host.reload(key)
        host.find.setText(query)
        host.next_match()
        return
    if kind=='Память':
        panel = Memory(host)
        for i in range(panel.rows.count()):
            if panel.rows.item(i).data(Qt.UserRole)[0]==key:
                panel.rows.setCurrentRow(i)
                break
    elif kind=='Документ':
        panel = Library(host)
        panel.query.setText(query)
        for i in range(panel.list.count()):
            if panel.list.item(i).data(Qt.UserRole)==key:
                panel.list.setCurrentRow(i)
                break
    else:
        panel = Board(host)
        if key is not None:
            panel.open_key(key)
    if panel.exec() and kind=='Документ' and panel.selected:
        host.set_files(host.paths()+[panel.selected])
    panel.deleteLater()
