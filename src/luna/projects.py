"""Each project is an independent workspace on disk. A single engine follows the selection."""
import json
import uuid
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLineEdit,QPlainTextEdit,
    QPushButton,QListWidget,QListWidgetItem,QMessageBox,QFileDialog,QLabel,QInputDialog,
    QComboBox,QCheckBox,QSplitter)
from .storage import database
from .export import export


def create(root,name,description):
    if not name.strip():
        raise ValueError('Укажи название проекта')
    folder = root/'projects'/uuid.uuid4().hex
    folder.mkdir(parents=True,mode=0o700)
    (folder/'project.json').write_text(json.dumps([name.strip(),description],ensure_ascii=False))
    return folder


def projects(root):
    yield root,'Личное','Основное пространство'
    for file in sorted((root/'projects').glob('*/project.json')):
        name,desc = json.loads(file.read_text())
        yield file.parent,name,desc


def switch(window,folder):
    if window.job or window.export_job or window.folder==folder:
        return
    target = database(folder)
    window.save_draft()
    window.settings.setValue('chat/'+window.folder.name,window.chat)
    window.db.close()
    window.folder = window.engine.folder = folder
    window.engine.excerpts = ''
    window.db = target
    window.chat = None
    window.history = []
    window.path = []
    window.find.clear()
    window.input.clear()
    window.settings.setValue('project',folder.name if folder!=window.root else '')
    window.refresh_project()
    last = window.settings.value('chat/'+folder.name,0,type=int)
    window.reload(last if target.execute('SELECT 1 FROM chats WHERE id=?',(last,)).fetchone() else None)


class Board(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Luna · Проекты')
        self.resize(930,640)
        self.host = parent
        self.db = parent.db
        box = QVBoxLayout(self)
        box.setContentsMargins(22,22,22,22)
        box.addWidget(QLabel('Проекты',objectName='brand'))
        top = QHBoxLayout()
        box.addLayout(top)
        self.spaces = QListWidget()
        self.spaces.setFlow(QListWidget.LeftToRight)
        self.spaces.setHorizontalScrollMode(QListWidget.ScrollPerPixel)
        self.spaces.setFixedHeight(104)
        top.addWidget(self.spaces,1)
        for folder,name,desc in projects(parent.root):
            item=QListWidgetItem('◈   '+name[:20]+'\n'+desc[:26])
            item.setData(Qt.UserRole,folder)
            item.setToolTip(desc)
            self.spaces.addItem(item)
            if folder==parent.folder:
                self.spaces.setCurrentItem(item)
        self.spaces.itemDoubleClicked.connect(self.open_space)
        tools = QVBoxLayout()
        top.addLayout(tools)
        for title,fn in [('＋ Проект',self.new_project),('Открыть',self.open_space)]:
            btn=QPushButton(title)
            btn.clicked.connect(fn)
            tools.addWidget(btn)
        self.info = QLabel(parent.project.text()+'   ·   '+str(parent.list.count())+' диал.   ·   '+
                           str(self.db.execute('SELECT count(*) FROM catalog').fetchone()[0])+' док.')
        self.info.setTextFormat(Qt.PlainText)
        box.addWidget(self.info)
        line = QHBoxLayout()
        box.addLayout(line)
        self.search = QLineEdit(placeholderText='Поиск заметок и задач')
        self.search.textChanged.connect(self.refresh)
        line.addWidget(self.search,1)
        for title,fn in [('Документы',parent.browse),('Память',parent.memory),('К диалогам',self.accept)]:
            btn = QPushButton(title)
            btn.clicked.connect(fn)
            line.addWidget(btn)
        split=QSplitter()
        box.addWidget(split,1)
        self.rows=QListWidget()
        self.rows.currentItemChanged.connect(self.choose)
        split.addWidget(self.rows)
        editor=QDialog(self,Qt.Widget)
        form=QVBoxLayout(editor)
        self.kind=QComboBox()
        self.kind.addItems(['Заметка','Задача'])
        self.title=QLineEdit(placeholderText='Название')
        self.body=QPlainTextEdit(placeholderText='Содержание')
        self.due=QLineEdit(placeholderText='Срок, например 25 декабря')
        self.complete=QCheckBox('Выполнено')
        for widget in (self.kind,self.title,self.body,self.due,self.complete):
            form.addWidget(widget)
        self.kind.currentIndexChanged.connect(self.task_fields)
        self.task_fields(0)
        split.addWidget(editor)
        split.setSizes([320,550])
        line=QHBoxLayout()
        box.addLayout(line)
        for title,fn in [('Новая',self.clear),('Из ответа',self.from_answer),('Экспорт MD',self.write),
                         ('Удалить',self.remove),('Сохранить',self.store)]:
            btn=QPushButton(title)
            btn.clicked.connect(fn)
            line.addWidget(btn)
        for btn in self.findChildren(QPushButton):
            btn.setAutoDefault(False)
        self.refresh()

    def task_fields(self,i):
        self.due.setVisible(bool(i))
        self.complete.setVisible(bool(i))

    def open_space(self,*args):
        switch(self.host,self.spaces.currentItem().data(Qt.UserRole))
        self.accept()

    def new_project(self):
        name,ok=QInputDialog.getText(self,'Проект','Название')
        if ok and name.strip():
            desc,ok=QInputDialog.getText(self,'Проект','Описание')
            if ok:
                switch(self.host,create(self.host.root,name,desc))
                self.accept()

    def refresh(self,*args):
        self.rows.clear()
        self.clear()
        for row in self.db.execute('SELECT * FROM materials ORDER BY done,id DESC'):
            key,kind,title,body,due,done=row
            if self.search.text().casefold() not in ' '.join(row[1:5]).casefold():
                continue
            item=QListWidgetItem(('✓ ' if done else '')+title+'\n'+kind+'   '+due)
            item.setData(Qt.UserRole,row)
            self.rows.addItem(item)

    def choose(self,item):
        if item:
            self.key,kind,title,body,due,done=item.data(Qt.UserRole)
            self.kind.setCurrentText(kind)
            self.title.setText(title)
            self.body.setPlainText(body)
            self.due.setText(due)
            self.complete.setChecked(bool(done))

    def clear(self):
        self.rows.setCurrentRow(-1)
        self.key=None
        self.title.clear()
        self.body.clear()
        self.due.clear()
        self.complete.setChecked(False)
        self.kind.setCurrentIndex(0)

    def from_answer(self):
        for role,body,source in reversed(self.host.history):
            if role=='assistant':
                self.clear()
                self.title.setText(self.host.title.toolTip())
                self.body.setPlainText((body+'\n\n'+source).strip())
                return

    def store(self):
        if not self.title.text().strip():
            self.title.setFocus()
            return
        task=self.kind.currentIndex()
        row=(self.key,self.kind.currentText(),self.title.text(),self.body.toPlainText(),
             self.due.text() if task else '',int(task and self.complete.isChecked()))
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO materials VALUES(?,?,?,?,?,?)',row)
        self.search.clear()
        self.refresh()

    def remove(self):
        if self.key and QMessageBox.question(self,'Удаление','Удалить выбранную запись?')==QMessageBox.Yes:
            with self.db:
                self.db.execute('DELETE FROM materials WHERE id=?',(self.key,))
            self.refresh()

    def write(self):
        name,_=QFileDialog.getSaveFileName(self,'Экспорт','Luna.md','Markdown (*.md)')
        if name:
            try:
                export(name,self.title.text(),[('user',self.body.toPlainText(),self.due.text())])
            except OSError as exc:
                QMessageBox.warning(self,'Экспорт',str(exc))
