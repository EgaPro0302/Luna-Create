"""Browse and search the local document cache without loading a language model."""
from contextlib import closing
from pathlib import Path
import sqlite3

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (QComboBox, QInputDialog, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QLineEdit, QPlainTextEdit, QMessageBox, QFileDialog)
from .documents import FORMATS, documents
from .config import MAX_FILES


def cached(file):
    if not file.exists():
        return []
    with closing(sqlite3.connect(file,timeout=.3)) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return sorted({r[0] for table in ('books','docs') if table in tables
                       for r in db.execute('SELECT path FROM '+table)},key=lambda p:Path(p).name.casefold())


def forget(file,path):
    with closing(sqlite3.connect(file,timeout=2)) as db, db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'ocr_progress' in tables:
            db.execute('DELETE FROM ocr_progress WHERE path=?',(path,))
        if 'vectors' in tables:
            db.execute('DELETE FROM vectors WHERE path=?',(path,))
        if 'books' in tables:
            db.execute('DELETE FROM passages WHERE book IN (SELECT id FROM books WHERE path=?)',(path,))
            db.execute('DELETE FROM books WHERE path=?',(path,))
        if 'docs' in tables:
            db.execute('DELETE FROM docs WHERE path=?',(path,))


class Search(QThread):
    state = Signal(str)
    def __init__(self,parent,path,query,drop=False):
        super().__init__(parent)
        self.file,self.path,self.query = parent.cache,path,query
        self.drop = drop
        self.rebuild = False
        self.result = ''
        self.error = ''

    def run(self):
        try:
            if self.rebuild:
                forget(self.file,self.path)
            if self.drop:
                forget(self.file,self.path)
                return
            group, = documents([self.path],self.query,self.file,self.isInterruptionRequested,
                               lambda _,s:self.state.emit(s))
            name,rows,total = group
            self.result = f'{name}   ·   Фрагментов в индексе: {total}\n\n'+'\n\n'.join(
                f'【 {label} 】\n{text}' for label,text in rows)
        except InterruptedError:
            self.error = 'Поиск остановлен.'
        except (ValueError,OSError,sqlite3.Error) as exc:
            self.error = str(exc)


class Library(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Luna · Библиотека')
        self.resize(820,620)
        self.cache = parent.folder/'documents.sqlite3'
        self.job = None
        self.selected = None
        self.attached = parent.paths()
        self.db = getattr(parent,'db',None)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22,20,22,22)
        layout.addWidget(QLabel('Библиотека',objectName='brand'))
        layout.addWidget(QLabel('Индексы и вложения этого чата. Поиск показывает ближайшие фрагменты без генерации.',objectName='hint'))
        tools = QHBoxLayout()
        layout.addLayout(tools)
        self.filter = QLineEdit(placeholderText='Файл, папка, коллекция или категория')
        self.type = QComboBox()
        self.type.addItems(['Все типы',*FORMATS])
        self.order = QComboBox()
        self.order.addItems(['Название','Сначала новые','Размер'])
        for tool in (self.filter,self.type,self.order):
            tools.addWidget(tool)
        self.filter.textChanged.connect(self.apply_filter)
        self.type.currentIndexChanged.connect(self.apply_filter)
        self.order.currentIndexChanged.connect(self.refresh)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self.changed)
        layout.addWidget(self.list,2)
        line = QHBoxLayout()
        layout.addLayout(line)
        self.query = QLineEdit(placeholderText='Слова для поиска или пустая строка для обзора')
        line.addWidget(self.query)
        self.query.returnPressed.connect(self.search)
        self.find = QPushButton('Найти',objectName='primary')
        self.find.clicked.connect(self.search)
        line.addWidget(self.find)
        self.view = QPlainTextEdit(readOnly=True)
        layout.addWidget(self.view,3)
        self.status = QLabel('',objectName='hint')
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.buttons = []
        for title,slot in [('Открыть файл',self.open_file),('Убрать индекс',self.remove),
                           ('В диалог',self.attach),('Закрыть',self.reject)]:
            btn = QPushButton(title)
            btn.clicked.connect(slot)
            actions.addWidget(btn)
            self.buttons.append(btn)
        more = QHBoxLayout()
        layout.addLayout(more)
        for text,fn in [('Просмотр PDF',self.preview),('Коллекция и категория',self.classify),('Обновить индекс',self.reindex)]:
            btn = QPushButton(text)
            btn.clicked.connect(fn)
            more.addWidget(btn)
            self.buttons.append(btn)
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.refresh()

    def preview(self):
        item = self.list.currentItem()
        if item and item.data(Qt.UserRole).lower().endswith('.pdf'):
            from .viewer import Viewer
            dialog = Viewer(self.parent(),item.data(Qt.UserRole))
            dialog.exec()
            dialog.deleteLater()
            self.refresh()
        else:
            self.status.setText('Выбери PDF из списка.')

    def classify(self):
        if not self.db or not self.list.currentItem():
            return
        path = self.list.currentItem().data(Qt.UserRole)
        old = self.records.get(path,('','', ''))
        name,ok = QInputDialog.getText(self,'Коллекция','Папка / коллекция',text=old[0])
        if ok:
            cat,ok = QInputDialog.getText(self,'Категория','Категория',text=old[1])
            if ok:
                with self.db:
                    self.db.execute("""INSERT INTO catalog(path,collection,category) VALUES(?,?,?)
                        ON CONFLICT(path) DO UPDATE SET collection=excluded.collection,category=excluded.category""",(path,name,cat))
                self.refresh()

    def reindex(self):
        if self.list.currentItem():
            self.search(rebuild=True)

    def apply_filter(self,*args):
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(self.filter.text().casefold() not in item.text().casefold() or
                bool(self.type.currentIndex() and not item.data(Qt.UserRole).lower().endswith(self.type.currentText())))
        if self.list.currentItem() and self.list.currentItem().isHidden():
            self.list.setCurrentRow(next((i for i in range(self.list.count()) if not self.list.item(i).isHidden()),-1))
        elif not self.list.currentItem():
            for i in range(self.list.count()):
                if not self.list.item(i).isHidden():
                    self.list.setCurrentRow(i)
                    break

    def refresh(self,*args):
        self.list.clear()
        try:
            paths = cached(self.cache)
        except sqlite3.Error as error:
            self.status.setText(str(error))
            paths = []
        self.known = set(paths)
        self.records = {p:(c,k,d) for p,c,k,d in self.db.execute('SELECT * FROM catalog')} if self.db else {}
        entries = list(dict.fromkeys(self.attached+paths+list(self.records)))
        sort = self.order.currentIndex()
        entries.sort(key=lambda p: (Path(p).name.casefold(),self.records.get(p,('','',''))[2],self.size(p))[sort],reverse=bool(sort))
        for path in entries:
            self.add(path)
        self.list.setCurrentRow(0)
        self.apply_filter()

    @staticmethod
    def size(path):
        try:
            return Path(path).stat().st_size
        except OSError:
            return -1

    def add(self,path):
        c,k,d = self.records.get(path,('','',''))
        state = 'есть индекс' if path in self.known else 'без индекса'
        size = self.size(path)
        details = f'{size/1024:.1f} КиБ · {state}' if size>=0 else 'недоступен'
        item = QListWidgetItem(Path(path).name+'    ·    '+details+'    '+d[:10]+'\n'+'   '.join([c,k,str(Path(path).parent)]))
        item.setToolTip(path)
        item.setData(Qt.UserRole,path)
        self.list.addItem(item)
        self.list.setCurrentItem(item)

    def changed(self,item):
        self.view.clear()
        self.status.clear()
        self.find.setEnabled(bool(item))
        for btn in self.buttons[1:3]:
            btn.setEnabled(bool(item))

    def open_file(self):
        path,_ = QFileDialog.getOpenFileName(self,'Документ','','Документы ('+' '.join('*'+s for s in FORMATS)+')')
        if path:
            if self.db:
                with self.db:
                    self.db.execute("INSERT OR IGNORE INTO catalog(path,collection,category) VALUES(?,'','')",(path,))
            self.filter.clear()
            self.type.setCurrentIndex(0)
            self.add(path)
            self.search()

    def attach(self):
        path = self.list.currentItem().data(Qt.UserRole)
        if path not in self.attached and len(self.attached)>=MAX_FILES:
            self.status.setText('Сначала открепи один из файлов в диалоге.')
        elif not Path(path).is_file():
            self.status.setText('Файл недоступен. Выбери его новое расположение.')
        else:
            self.selected = path
            self.accept()

    def remove(self):
        if QMessageBox.question(self,'Индекс','Убрать индекс? Исходный файл, вложения и история сохранятся.')==QMessageBox.Yes:
            self.search(drop=True)

    def search(self,checked=False,drop=False,rebuild=False):
        if self.job:
            if not self.job.drop:
                self.job.requestInterruption()
            return
        if not self.list.currentItem():
            return
        self.view.clear()
        self.status.setText('Обработка…')
        for widget in [self.filter,self.type,self.order,self.list,self.query,*self.buttons]:
            widget.setEnabled(False)
        self.find.setText('Остановить')
        self.find.setEnabled(not drop)
        path = self.list.currentItem().data(Qt.UserRole)
        self.job = Search(self,path,self.query.text().strip() or 'Дай обзор',drop)
        self.job.rebuild = rebuild
        self.job.state.connect(self.status.setText)
        self.job.finished.connect(self.finished_search)
        self.job.start()

    def finished_search(self):
        job,self.job = self.job,None
        for widget in [self.filter,self.type,self.order,self.find,self.list,self.query,*self.buttons]:
            widget.setEnabled(True)
        self.find.setText('Найти')
        if job.drop or not job.error:
            self.refresh()
            for i in range(self.list.count()):
                if self.list.item(i).data(Qt.UserRole)==job.path:
                    self.list.setCurrentRow(i)
                    break
        self.view.setPlainText(job.result)
        self.status.setText(job.error or ('Индекс убран' if job.drop else 'Готово'))
        job.deleteLater()

    def reject(self):
        if self.job:
            self.job.requestInterruption()
        else:
            super().reject()
