import os, sys, html, logging
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QStandardPaths, QSettings
from PySide6.QtGui import QIcon, QTextDocument, QTextOption, QDesktopServices
from PySide6.QtSvgWidgets import QSvgWidget
from .engine import Engine, ASSETS, MODEL, database
from .documents import FORMATS

ICON = str(ASSETS/'luna.svg')
def label(text,name='hint'):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    return w

def button(text,slot,name=''):
    w = QPushButton(text)
    w.setCursor(Qt.PointingHandCursor)
    w.setObjectName(name)
    w.clicked.connect(slot)
    return w

def row(layout):
    box = QHBoxLayout()
    layout.addLayout(box)
    return box

class Input(QPlainTextEdit):
    submit = Signal()
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter) and not event.modifiers():
            self.submit.emit()
        else:
            super().keyPressEvent(event)

class Transcript(QTextBrowser):
    def loadResource(self,*args):
        return None

class Job(QThread):
    piece = Signal(str)
    usage = Signal(int)
    def __init__(self,engine,args=None):
        super().__init__()
        self.engine,self.args = engine,args
        self.error = self.source = ''
        self.cancelled = False
    def run(self):
        try:
            if self.args is None:
                self.engine.start()
            else:
                self.source = self.engine.answer(*self.args,self.piece.emit,self.usage.emit,self.isInterruptionRequested)
        except Exception as exc:
            logging.warning('Request failed: %s',type(exc).__name__)
            self.error = str(exc) if isinstance(exc,(ValueError,RuntimeError)) else 'Не удалось прочитать файл или получить ответ. Проверьте документ и модель.'

class Window(QWidget):
    def __init__(self,folder):
        super().__init__()
        self.setWindowTitle('Luna')
        self.setWindowIcon(QIcon(ICON))
        self.resize(1180,780)
        self.setMinimumSize(900,620)
        self.db = database(folder)
        self.settings = QSettings(str(folder/'window.ini'),QSettings.IniFormat)
        if geo:=self.settings.value('geometry'):
            self.restoreGeometry(geo)
        self.engine = Engine()
        self.job = self.chat = self.path = None
        self.closing = False
        self.partial = ''
        self.history = []
        root = QHBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        side = QFrame(objectName='sidebar')
        side.setFixedWidth(256)
        root.addWidget(side)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(16,26,16,20)
        nav.setSpacing(10)
        brand = row(nav)
        logo = QSvgWidget(ICON)
        logo.setFixedSize(44,44)
        brand.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        brand.addLayout(titles,1)
        titles.addWidget(label('Luna','brand'))
        titles.addWidget(label('Локальный ассистент'))
        nav.addSpacing(15)
        self.new = button('＋   Новый диалог',self.create,'primary')
        nav.addWidget(self.new)
        nav.addSpacing(16)
        nav.addWidget(label('   ДИАЛОГИ','tag'))
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        self.list.currentItemChanged.connect(self.select)
        nav.addWidget(self.list,1)
        self.files = button('▤    Файлы',self.attach,'nav')
        nav.addWidget(self.files)
        nav.addWidget(button('◇    Память',self.memory,'nav'))
        nav.addWidget(button('◉    Модель',self.model,'nav'))
        nav.addWidget(button('⚙    Настройки',self.options,'nav'))
        main = QVBoxLayout()
        root.addLayout(main,1)
        main.setContentsMargins(26,24,32,14)
        header = row(main)
        self.title = label('Новый диалог','heading')
        header.addWidget(self.title,1)
        self.state = label('◌   Загрузка модели')
        header.addWidget(self.state)
        self.usage = label('  ·  0 %')
        self.usage.setToolTip('Оценка занятого контекста последнего запроса из 4096 токенов')
        header.addWidget(self.usage)
        self.stack = QStackedWidget()
        main.addWidget(self.stack,1)
        welcome = QWidget()
        hero = QVBoxLayout(welcome)
        hero.setSpacing(12)
        hero.addStretch()
        moon = QSvgWidget(ICON)
        moon.setFixedSize(88,88)
        hero.addWidget(moon,0,Qt.AlignCenter)
        hero.addWidget(label('Чем помочь?','hero'),0,Qt.AlignCenter)
        hero.addWidget(label('Диалоги и документы остаются на этом компьютере.'),0,Qt.AlignCenter)
        hero.addSpacing(12)
        choices = row(hero)
        choices.addStretch()
        choices.addWidget(button('Разобрать документ',self.analyze))
        choices.addWidget(button('Составить план',self.plan))
        choices.addStretch()
        hero.addStretch()
        self.stack.addWidget(welcome)
        self.view = Transcript()
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(lambda u: QDesktopServices.openUrl(u) if u.scheme() in ('https','http') else None)
        self.view.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.stack.addWidget(self.view)
        self.notice = label('')
        self.notice.setWordWrap(True)
        self.notice.setStyleSheet('color:#f5a6b6')
        main.addWidget(self.notice)
        panel = QFrame(objectName='composer')
        main.addWidget(panel)
        compose = QVBoxLayout(panel)
        compose.setContentsMargins(12,9,12,12)
        self.input = Input(objectName='input')
        self.input.setPlaceholderText('Напишите Луне…')
        self.input.setFixedHeight(68)
        self.input.submit.connect(self.send)
        compose.addWidget(self.input)
        tools = row(compose)
        self.add = button('＋  Файл',self.attach)
        tools.addWidget(self.add)
        self.chip = button('',self.detach)
        self.chip.hide()
        tools.addWidget(self.chip)
        tools.addStretch()
        self.go = button('Отправить  ↑',self.action,'primary')
        tools.addWidget(self.go)
        foot = row(main)
        foot.addWidget(label('Enter — отправить     ·     Shift + Enter — новая строка'))
        foot.addStretch()
        self.copy = button('Копировать ответ',self.copy_last,'nav')
        foot.addWidget(self.copy)
        self.reload()
        self.input.setFocus()
        self.start(None)

    def reload(self,active=None):
        self.list.blockSignals(True)
        self.list.clear()
        for key,title,date in self.db.execute('SELECT * FROM chats ORDER BY updated DESC,id DESC'):
            item = QListWidgetItem(self.list.fontMetrics().elidedText(title,Qt.ElideRight,196))
            item.setData(Qt.UserRole,key)
            item.setData(Qt.UserRole+1,title)
            item.setToolTip(title+' · '+date)
            self.list.addItem(item)
            if key==active:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        if not self.list.count():
            self.create()
        elif active is None:
            self.list.setCurrentRow(0)
        else:
            self.select(self.list.currentItem())

    def create(self):
        if self.chat and not self.history:
            self.input.setFocus()
            return
        with self.db:
            key = self.db.execute("INSERT INTO chats VALUES(NULL,'Новый диалог',datetime('now','localtime'))").lastrowid
        self.reload(key)

    def select(self,item):
        if not item:
            return
        key = item.data(Qt.UserRole)
        if self.chat!=key:
            self.detach()
            self.input.clear()
            self.notice.clear()
            self.usage.setText('  ·  0 %')
        self.chat = key
        self.title.setText(self.title.fontMetrics().elidedText(item.data(Qt.UserRole+1),Qt.ElideRight,240))
        self.history = self.db.execute('SELECT role,body,source FROM messages WHERE chat=? ORDER BY id',(key,)).fetchall()
        self.draw()

    def menu(self,point):
        item = self.list.itemAt(point)
        if not item:
            return
        self.list.setCurrentItem(item)
        menu = QMenu(self)
        rename = menu.addAction('Переименовать')
        delete = menu.addAction('Удалить диалог')
        action = menu.exec(self.list.mapToGlobal(point))
        if action==rename:
            title,ok = QInputDialog.getText(self,'Диалог','Название',text=item.data(Qt.UserRole+1))
            if ok and title.strip():
                with self.db:
                    self.db.execute('UPDATE chats SET title=? WHERE id=?',(title.strip()[:90],self.chat))
                self.reload(self.chat)
        elif action==delete and QMessageBox.question(self,'История','Удалить этот диалог целиком?')==QMessageBox.Yes:
            with self.db:
                self.db.execute('DELETE FROM chats WHERE id=?',(self.chat,))
            self.chat = None
            self.reload()

    def draw(self):
        self.stack.setCurrentIndex(int(bool(self.history)))
        self.copy.setVisible(any(r=='assistant' for r,_,_ in self.history))
        output = []
        for role,text,source in self.history + ([('assistant',self.partial,'')] if self.partial else []):
            user = role=='user'
            name = 'Вы' if user else 'Luna'
            color = '#beb7ce' if user else '#c099ff'
            output.append(f'<p style="color:{color};font-weight:bold">{name}</p>')
            if user:
                output.append('<p>'+html.escape(text).replace('\n','<br>')+'</p>')
            else:
                doc = QTextDocument()
                doc.setMarkdown(text,QTextDocument.MarkdownNoHTML)
                output.append(doc.toHtml().split('<body',1)[1].split('>',1)[1].split('</body>')[0])
            if source:
                output.append('<p style="color:#B6AFC4;font-size:13px">'+html.escape(source)+'</p>')
            output.append('<br>')
        self.view.setHtml(''.join(output))
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def copy_last(self):
        for role,text,_ in reversed(self.history):
            if role=='assistant':
                QApplication.clipboard().setText(text)
                return

    def attach(self):
        if self.job and self.job.args is not None:
            return
        desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        path,_ = QFileDialog.getOpenFileName(self,'Выберите документ',desktop,
                        'Документы ('+' '.join('*'+s for s in FORMATS)+')')
        if path:
            self.path = path
            self.chip.setText(Path(path).name[:27]+'   ×')
            self.chip.setToolTip(path+' — убрать вложение')
            self.chip.show()
            self.input.setFocus()

    def detach(self):
        self.path = None
        self.chip.hide()

    def analyze(self):
        self.attach()
        if self.path:
            self.input.setPlainText('Выдели главное в документе.')

    def plan(self):
        self.input.setPlainText('Помоги составить план на неделю. Сначала уточни мои цели.')
        self.input.setFocus()

    def memory(self):
        text,ok = QInputDialog.getMultiLineText(self,'Личная память',
            'Заметки для всех диалогов (до 600 символов)',self.notes())
        if ok:
            if len(text)>600:
                QMessageBox.warning(self,'Память','Заметка не сохранена. Сократите её до 600 символов.')
                return
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO preferences VALUES('notes',?)",(text,))

    def notes(self):
        return dict(self.db.execute("SELECT * FROM preferences")).get('notes','')

    def model(self):
        QMessageBox.information(self,'Локальная модель',
            f'{MODEL}\nllama.cpp · CPU · контекст 4096 токенов\nLuna Route 0.1 · выбор фрагментов документа\n\n{self.state.text()}')

    def options(self):
        size,ok = QInputDialog.getInt(self,'Настройки','Размер текста диалога (пт)',self.view.font().pointSize() if self.view.font().pointSize()>0 else 12,9,24)
        if ok:
            self.settings.setValue('size',size)
            self.view.setStyleSheet(f'font-size:{size}pt')
            self.draw()

    def action(self):
        if self.job:
            self.job.cancelled = True
            self.job.requestInterruption()
            self.go.setEnabled(False)
            self.state.setText('Останавливаю…')
        else:
            self.send()

    def send(self):
        q = self.input.toPlainText().strip()
        if self.job or not q:
            return
        args = (self.history.copy(),q,self.path,self.notes())
        source = Path(self.path).name if self.path else ''
        with self.db:
            if not self.history and self.list.currentItem().text()=='Новый диалог':
                self.db.execute('UPDATE chats SET title=? WHERE id=?',(' '.join(q.split())[:48],self.chat))
            self.db.execute("UPDATE chats SET updated=datetime('now','localtime') WHERE id=?",(self.chat,))
            self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,?)",(self.chat,q,source))
        self.input.clear()
        self.reload(self.chat)
        self.start(args)

    def start(self,args):
        self.notice.clear()
        self.job = Job(self.engine,args)
        self.job.piece.connect(self.chunk)
        self.job.usage.connect(lambda n:self.usage.setText(f'  ·  {n} %'))
        self.job.finished.connect(self.done)
        self.go.setEnabled(args is not None)
        if args is not None:
            self.go.setText('Остановить')
            self.state.setText('◌   Luna отвечает…')
            for w in (self.list,self.new,self.files,self.add,self.chip):
                w.setEnabled(False)
        self.job.start()

    def chunk(self,text):
        self.partial += text
        self.draw()

    def done(self):
        job,self.job = self.job,None
        stopped = job.cancelled
        ready = self.engine.process and self.engine.process.poll() is None
        self.state.setText('●   Qwen2.5 · 1.5B' if ready else '○   Модель недоступна')
        self.state.setStyleSheet('color:#65C99A' if ready else 'color:#F0788B')
        self.notice.setText(job.error or ('Ответ остановлен.' if stopped else ''))
        if job.args is not None:
            if self.partial:
                text = self.partial + ('\n\n[Ответ прерван]' if stopped or job.error else '')
                source = 'Источник · '+job.source if job.source else ''
                with self.db:
                    self.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,?)",(self.chat,text,source))
                self.history.append(('assistant',text,source))
            elif not stopped and not job.error:
                self.notice.setText('Модель вернула пустой ответ.')
            self.partial = ''
            self.draw()
            if not job.error:
                self.detach()
        self.go.setText('Отправить  ↑')
        for w in (self.list,self.new,self.files,self.add,self.chip,self.go):
            w.setEnabled(True)
        self.input.setFocus()
        job.deleteLater()
        if self.closing:
            self.close()

    def closeEvent(self,event):
        if self.job:
            self.closing = True
            self.job.cancelled = True
            self.job.requestInterruption()
            self.hide()
            event.ignore()
            return
        self.settings.setValue('geometry',self.saveGeometry())
        self.engine.stop()
        self.db.close()
        event.accept()

def main():
    os.umask(0o077)
    app = QApplication(sys.argv)
    app.setApplicationName('Luna')
    app.setStyle('Fusion')
    app.setStyleSheet((ASSETS/'style.qss').read_text())
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    folder.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=folder/'luna.log',level=logging.WARNING)
    window = Window(folder)
    window.view.setStyleSheet(f"font-size:{window.settings.value('size',12)}pt")
    window.show()
    sys.exit(app.exec())

if __name__=='__main__':
    main()
