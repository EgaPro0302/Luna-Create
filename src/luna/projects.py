"""Each project is an independent workspace on disk. A single engine follows the selection."""
import json
import uuid
import re
from pathlib import Path
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLineEdit,QPlainTextEdit,
    QPushButton,QListWidget,QListWidgetItem,QMessageBox,QFileDialog,QLabel,QInputDialog,
    QComboBox,QCheckBox,QSplitter,QTextBrowser,QTabWidget)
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
        try:
            name,desc = json.loads(file.read_text())
            if not isinstance(name,str) or not isinstance(desc,str):
                raise ValueError()
        except (ValueError,TypeError,OSError):
            import logging
            logging.warning('Cannot read project metadata')
            name,desc = 'Проект '+file.parent.name[:6],'Ошибка чтения описания'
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
    window.sync_picker()
    last = window.settings.value('chat/'+folder.name,0,type=int)
    window.reload(last if target.execute('SELECT 1 FROM chats WHERE id=?',(last,)).fetchone() else None)
    if not window.effects['reduce']:
        from .visuals import fade
        fade(window.project)


class Preview(QTextBrowser):
    def loadResource(self,*args):
        return None


class Board(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('Luna · Проекты')
        self.resize(1050,760)
        self.host = parent
        self.db = parent.db
        self.key = None
        self.dirty = False
        self.loading = True
        self.timer = QTimer(self,interval=900,singleShot=True)
        self.timer.timeout.connect(self.flush)
        box = QVBoxLayout(self)
        box.setContentsMargins(22,22,22,22)
        header = QHBoxLayout()
        box.addLayout(header)
        header.addWidget(QLabel('Проекты',objectName='brand'))
        header.addStretch()
        self.show_archived = QCheckBox('Показать архив проектов')
        header.addWidget(self.show_archived)
        self.toggle_archive = QPushButton('В архив / вернуть')
        self.toggle_archive.clicked.connect(self.archive_space)
        header.addWidget(self.toggle_archive)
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
        self.show_archived.toggled.connect(self.filter_spaces)
        self.filter_spaces()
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
        self.sort = QComboBox()
        self.sort.addItems(['Новые','Название','Папка'])
        self.archives = QCheckBox('Архив')
        self.archives.toggled.connect(self.refresh)
        self.sort.currentIndexChanged.connect(self.refresh)
        line.addWidget(self.sort)
        line.addWidget(self.archives)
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
        self.folder = QLineEdit(placeholderText='Папка / раздел')
        self.tags = QLineEdit(placeholderText='#теги')
        self.archive = QCheckBox('В архив')
        self.status = QLabel(objectName='hint')
        head = QHBoxLayout()
        form.addLayout(head)
        for widget in (self.kind,self.title,self.archive):
            head.addWidget(widget)
        meta = QHBoxLayout()
        form.addLayout(meta)
        for widget in (self.folder,self.tags):
            meta.addWidget(widget)
        self.tabs = QTabWidget()
        self.preview = Preview()
        self.preview.setOpenLinks(False)
        self.preview.anchorClicked.connect(self.jump)
        self.tabs.addTab(self.body,'Markdown')
        self.tabs.addTab(self.preview,'Просмотр')
        self.tabs.currentChanged.connect(self.render)
        self.body.setPlaceholderText('Пиши в Markdown. Для связи укажи [[Название заметки]].')
        form.addWidget(self.tabs,1)
        for widget in (self.due,self.complete,self.status):
            form.addWidget(widget)
        for signal in (self.kind.currentIndexChanged,self.title.textChanged,self.body.textChanged,
                       self.tags.textChanged,self.folder.textChanged,self.archive.toggled,
                       self.due.textChanged,self.complete.toggled):
            signal.connect(self.change)
        self.kind.currentIndexChanged.connect(self.task_fields)
        self.task_fields(0)
        split.addWidget(editor)
        split.setSizes([320,550])
        line=QHBoxLayout()
        box.addLayout(line)
        for title,fn in [('Новая',self.clear),('Из ответа',self.from_answer),('Экспорт MD',self.write),
                         ('Версии',self.versions),('В чат',self.insert),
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

    def filter_spaces(self):
        for i in range(self.spaces.count()):
            item = self.spaces.item(i)
            folder = item.data(Qt.UserRole)
            archived = self.host.settings.value('archive/'+folder.name,False,type=bool)
            item.setHidden(archived and folder!=self.host.folder and not self.show_archived.isChecked())
            item.setText(('▣   ' if archived else '◈   ')+item.text()[4:])
        if self.spaces.currentItem() and self.spaces.currentItem().isHidden():
            self.spaces.setCurrentRow(0)

    def archive_space(self):
        item = self.spaces.currentItem()
        if not item:
            return
        folder = item.data(Qt.UserRole)
        if folder==self.host.root:
            self.status.setText('Личное пространство всегда открыто')
            return
        key = 'archive/'+folder.name
        archived = not self.host.settings.value(key,False,type=bool)
        self.host.settings.setValue(key,archived)
        self.filter_spaces()
        self.status.setText('Проект в архиве. Активный проект виден до переключения.' if archived else 'Проект восстановлен')

    def open_space(self,*args):
        self.flush()
        switch(self.host,self.spaces.currentItem().data(Qt.UserRole))
        self.accept()

    def new_project(self):
        name,ok=QInputDialog.getText(self,'Проект','Название')
        if ok and name.strip():
            desc,ok=QInputDialog.getText(self,'Проект','Описание')
            if ok:
                self.flush()
                switch(self.host,create(self.host.root,name,desc))
                self.accept()

    def change(self,*args):
        if not self.loading:
            self.dirty = True
            self.status.setText('Сохранение…')
            self.timer.start()

    def done(self,result):
        self.flush()
        super().done(result)

    def flush(self,refresh=True):
        self.timer.stop()
        if not self.dirty:
            return
        title = self.title.text().strip() or self.body.toPlainText().strip()[:48].split('\n')[0]
        if not title and not self.key and not self.due.text().strip() and not self.body.toPlainText().strip():
            return
        row = (self.kind.currentText(),title or 'Без названия',self.body.toPlainText(),
               self.due.text() if self.kind.currentIndex() else '',int(self.complete.isChecked() and self.kind.currentIndex()),
               self.folder.text().strip(),self.tags.text().strip(),int(self.archive.isChecked()))
        with self.db:
            if self.key and not self.db.execute('SELECT 1 FROM revisions WHERE material=?',(self.key,)).fetchone():
                old=self.db.execute('SELECT kind,title,body,due,done FROM materials WHERE id=?',(self.key,)).fetchone()
                if old:
                    self.db.execute('INSERT INTO revisions(material,snapshot) VALUES(?,?)',
                                    (self.key,json.dumps((*old,'','',0),ensure_ascii=False)))
            key = self.db.execute("""INSERT INTO materials VALUES(?,?,?,?,?,?)
                ON CONFLICT(id) DO UPDATE SET kind=excluded.kind,title=excluded.title,
                body=excluded.body,due=excluded.due,done=excluded.done""",(self.key,*row[:5])).lastrowid
            key = self.key or key
            self.db.execute("INSERT OR REPLACE INTO organization VALUES(?,?,?,?)",(key,*row[5:]))
            self.db.execute("INSERT INTO revisions(material,snapshot) VALUES(?,?)",
                            (key,json.dumps(row,ensure_ascii=False)))
        self.key = key
        self.dirty = False
        self.status.setText('Сохранено локально')
        if refresh:
            self.populate(key)

    def populate(self,active=None):
        self.rows.blockSignals(True)
        self.rows.clear()
        order = ['m.done,m.id DESC','m.title','folder,m.title'][self.sort.currentIndex()]
        for row in self.db.execute("""SELECT m.*,coalesce(folder,''),coalesce(tags,''),coalesce(archived,0)
                FROM materials m LEFT JOIN organization ON m.id=material
                WHERE coalesce(archived,0)=? ORDER BY """+order,(int(self.archives.isChecked()),)):
            key,kind,title,body,due,done,folder,tags,archived=row
            if self.search.text().casefold() not in ' '.join((title,body,due,kind,folder,tags)).casefold():
                continue
            item=QListWidgetItem(('✓ ' if done else '')+title+'\n'+'  ·  '.join(filter(None,[kind,folder,tags,due])))
            item.setData(Qt.UserRole,row)
            self.rows.addItem(item)
            if key==active:
                self.rows.setCurrentItem(item)
        self.rows.blockSignals(False)

    def refresh(self,*args):
        self.clear()
        self.populate()

    def choose(self,item,*args):
        if item:
            row = item.data(Qt.UserRole)
            pending = self.dirty
            self.flush(False)
            self.load(row)
            if pending:
                QTimer.singleShot(0,self,self.reselect)

    def reselect(self):
        if self.isVisible():
            self.populate(self.key)

    def load(self,row):
        self.loading = True
        self.key,kind,title,body,due,done,folder,tags,archived=row
        self.kind.setCurrentText(kind)
        self.title.setText(title)
        self.body.setPlainText(body)
        self.due.setText(due)
        self.complete.setChecked(bool(done))
        self.folder.setText(folder)
        self.tags.setText(tags)
        self.archive.setChecked(bool(archived))
        self.status.clear()
        self.tabs.setCurrentIndex(0)
        self.dirty = self.loading = False

    def clear(self):
        self.flush()
        self.rows.setCurrentRow(-1)
        self.load((None,'Заметка','','','',0,'','',0))

    def render(self,index):
        if index==1:
            self.targets = []
            def link(match):
                self.targets.append(match[1])
                return f'[{match[1]}](note:{len(self.targets)-1})'
            self.preview.setMarkdown(re.sub(r'\[\[([^\[\]\n]+)\]\]',link,self.body.toPlainText()))

    def jump(self,url):
        if url.scheme()=='note' and url.path().isdigit() and int(url.path())<len(self.targets):
            name=self.targets[int(url.path())]
            keys=self.db.execute('SELECT id FROM materials WHERE title=?',(name,)).fetchall()
            if len(keys)==1:
                self.open_key(keys[0][0])
            else:
                self.status.setText('Название не найдено или повторяется · '+name)

    def open_key(self,key):
        self.flush()
        self.search.clear()
        row = self.db.execute('SELECT archived FROM organization WHERE material=?',(key,)).fetchone()
        self.archives.setChecked(bool(row and row[0]))
        self.populate(key)
        self.choose(self.rows.currentItem())

    def versions(self):
        self.flush()
        rows = list(self.db.execute('SELECT id,created,snapshot FROM revisions WHERE material=? ORDER BY id DESC',(self.key,)))
        if not rows:
            self.status.setText('Пока нет сохранённых версий')
            return
        choices = {f'{i} · {date} UTC · {json.loads(data)[1]}':data for i,date,data in rows}
        name,ok=QInputDialog.getItem(self,'Версии','Восстановить как новую версию',list(choices),0,False)
        if ok:
            self.load((self.key,*json.loads(choices[name])))
            self.change()
            self.flush()

    def insert(self):
        if self.body.toPlainText().strip():
            self.flush()
            self.host.input.appendPlainText('Заметка «'+self.title.text()+'»\n'+self.body.toPlainText())
            self.accept()

    def from_answer(self):
        for role,body,source in reversed(self.host.history):
            if role=='assistant':
                self.clear()
                self.title.setText(self.host.title.toolTip())
                self.body.setPlainText((body+'\n\n'+source).strip())
                return

    def store(self):
        self.flush()
        self.search.clear()
        self.refresh()

    def remove(self):
        if self.key and QMessageBox.question(self,'Удаление','Удалить выбранную запись?')==QMessageBox.Yes:
            self.timer.stop()
            self.dirty = False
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
