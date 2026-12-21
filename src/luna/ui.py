import os, sys, html, logging
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt, QThread, Signal, QTimer, QStandardPaths, QSettings
from PySide6.QtGui import QIcon, QTextDocument, QTextOption, QDesktopServices
from PySide6.QtSvgWidgets import QSvgWidget
from .engine import Engine
from .router import ASSETS
from .storage import database
from .dialogs import Memory, Files, Settings
from .config import DEFAULT_CONTEXT, CONTEXTS, MODEL
from .memory import COMMAND, save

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
        except InterruptedError:
            self.cancelled = True
        except Exception as exc:
            if self.cancelled:
                return
            logging.warning('Request failed: %s',type(exc).__name__)
            self.error = str(exc) if isinstance(exc,(ValueError,RuntimeError)) else 'Нет ответа от модели. Повторите запрос или запустите bash setup.sh для восстановления.'

class Window(QWidget):
    def __init__(self,folder):
        super().__init__()
        self.setWindowTitle('Luna 0.1.1')
        self.setWindowIcon(QIcon(ICON))
        self.resize(1180,780)
        self.setMinimumSize(900,620)
        self.db = database(folder)
        self.settings = QSettings(str(folder/'window.ini'),QSettings.IniFormat)
        if geo:=self.settings.value('geometry'):
            self.restoreGeometry(geo)
        self.folder = folder
        limit = self.settings.value('context',DEFAULT_CONTEXT,type=int)
        self.engine = Engine(folder,limit if limit in CONTEXTS else DEFAULT_CONTEXT)
        self.draw_timer = QTimer(self,interval=90,singleShot=True)
        self.draw_timer.timeout.connect(self.draw)
        self.pulse = QTimer(self,interval=320)
        self.pulse.timeout.connect(self.animate)
        self.frame = 0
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
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        header.addWidget(self.title,1)
        self.state = label('◌   Загрузка модели')
        self.state.setMinimumWidth(145)
        header.addWidget(self.state)
        self.usage = label('0 %')
        self.usage.setMinimumWidth(144)
        self.usage.setToolTip('Доля контекста, занятая последним запросом')
        header.addWidget(self.usage)
        self.meter = QProgressBar()
        self.meter.setFixedHeight(4)
        self.meter.setTextVisible(False)
        self.meter.setRange(0,0)
        main.addWidget(self.meter)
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
        self.count = 60
        self.older = button('Показать предыдущие сообщения',self.more)
        main.insertWidget(2,self.older)
        self.view = Transcript()
        self.view.setStyleSheet(f"font-size:{self.settings.value('size',12)}pt")
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(lambda u: QDesktopServices.openUrl(u) if u.scheme() in ('https','http') else None)
        self.view.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.stack.addWidget(self.view)
        self.notice = label('')
        self.notice.setWordWrap(True)
        self.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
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
        self.chip = button('',self.attach)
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
            item.setText(item.text()+"\n"+date[:16])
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
            self.count = 60
            self.detach()
            self.input.clear()
            self.notice.clear()
            self.set_usage(0)
        self.chat = key
        self.title.setToolTip(item.data(Qt.UserRole+1))
        self.title.setText(self.title.fontMetrics().elidedText(item.data(Qt.UserRole+1),Qt.ElideRight,205))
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

    def more(self):
        bar = self.view.verticalScrollBar()
        distance = bar.maximum()-bar.value()
        self.count += 60
        self.draw()
        bar.setValue(bar.maximum()-distance)

    def draw(self):
        self.older.setVisible(len(self.history)>self.count)
        self.stack.setCurrentIndex(int(bool(self.history)))
        self.copy.setVisible(any(r=='assistant' for r,_,_ in self.history))
        output = []
        for role,text,source in self.history[-self.count:] + ([('assistant',self.partial,'')] if self.partial else []):
            user = role=='user'
            name = 'Вы' if user else 'Luna'
            color = '#beb7ce' if user else '#c099ff'
            bg = '#302440' if user else '#211f2a'
            output.append(f'<table width="100%" bgcolor="{bg}" cellspacing="0" cellpadding="13"><tr><td>'
                          f'<span style="color:{color};font-weight:bold">{name}</span>')
            if user:
                output.append('<p>'+html.escape(text).replace('\n','<br>')+'</p>')
            else:
                doc = QTextDocument()
                doc.setMarkdown(text,QTextDocument.MarkdownNoHTML)
                output.append(doc.toHtml().split('<body',1)[1].split('>',1)[1].split('</body>')[0])
            if source:
                output.append('<p style="color:#B6AFC4;font-size:13px">'+html.escape(source).replace('\n','<br>')+'</p>')
            output.append('</td></tr></table><p style="font-size:4px"></p>')
        bar = self.view.verticalScrollBar()
        follow = bar.maximum()-bar.value()<30 or not self.partial
        position = bar.value()
        self.view.setHtml(''.join(output))
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum() if follow else position)

    def copy_last(self):
        for role,text,_ in reversed(self.history):
            if role=='assistant':
                QApplication.clipboard().setText(text)
                return

    def paths(self):
        if not self.path:
            return []
        return self.path if isinstance(self.path,list) else [self.path]

    def attach(self):
        if self.job and self.job.args is not None:
            return
        dialog = Files(self,self.paths())
        if dialog.exec():
            self.path = dialog.selected
            self.chip.setText(f'Документы · {len(self.path)}  ▾')
            self.chip.setToolTip('\n'.join(self.path))
            self.chip.setVisible(bool(self.path))
            self.input.setFocus()
        dialog.deleteLater()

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
        dialog = Memory(self)
        dialog.exec()
        dialog.deleteLater()

    def model(self):
        QMessageBox.information(self,'Локальная модель',
            f'{MODEL}\nllama.cpp · CPU · контекст {self.engine.limit} токенов\nLuna Route · выбор фрагментов документа\n\n{self.state.text()}')

    def options(self):
        dialog = Settings(self)
        if dialog.exec():
            size = dialog.size.value()
            self.settings.setValue('size',size)
            self.settings.setValue('context',int(dialog.context.currentText()))
            self.settings.setValue('previous',dialog.previous.isChecked())
            self.settings.sync()
            self.view.setStyleSheet(f'font-size:{size}pt')
            self.draw()
        dialog.deleteLater()

    def animate(self):
        self.frame = (self.frame+1)%4
        text = 'Luna отвечает' if self.job and self.job.args else 'Загрузка модели'
        self.state.setText(text+' ·'*(1+self.frame))

    def set_usage(self,n):
        self.used = n
        limit = self.engine.limit
        self.usage.setText(f'{n} / {limit}  ·  {n/limit:.0%}')
        self.meter.setRange(0,limit)
        self.meter.setValue(n)

    def action(self):
        if self.job:
            self.job.cancelled = True
            self.job.requestInterruption()
            self.pulse.stop()
            self.engine.interrupt()
            self.go.setEnabled(False)
            self.state.setText('Останавливаю…')
        else:
            self.send()

    def send(self):
        q = self.input.toPlainText().strip()
        if self.job or not q:
            return
        command = COMMAND.match(q) if not self.path else None
        if command:
            try:
                save(self.db,'Факты',command.group(1))
            except ValueError as exc:
                self.notice.setText(str(exc))
                return
            self.input.clear()
            self.notice.setText('Сохранено в разделе «Память».')
            self.notice.setStyleSheet('color:#65C99A')
            return
        scope = (self.chat,self.settings.value('previous',True,type=bool))
        args = (self.history[-40:],q,self.paths(),scope)
        source = ', '.join(Path(p).name for p in self.paths())
        with self.db:
            if not self.history and self.list.currentItem().data(Qt.UserRole+1)=='Новый диалог':
                self.db.execute('UPDATE chats SET title=? WHERE id=?',(' '.join(q.split())[:48],self.chat))
            self.db.execute("UPDATE chats SET updated=datetime('now','localtime') WHERE id=?",(self.chat,))
            self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,?)",(self.chat,q,source))
        self.input.clear()
        self.count = 60
        self.reload(self.chat)
        self.start(args)

    def start(self,args):
        self.notice.clear()
        self.job = Job(self.engine,args)
        self.job.piece.connect(self.chunk)
        self.job.usage.connect(self.set_usage)
        self.pulse.start()
        self.meter.setRange(0,0)
        self.notice.setStyleSheet('color:#f5a6b6')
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
        if not self.draw_timer.isActive():
            self.draw_timer.start()

    def done(self):
        job,self.job = self.job,None
        self.pulse.stop()
        self.draw_timer.stop()
        self.set_usage(getattr(self,'used',0))
        stopped = job.cancelled
        if stopped:
            job.error = ''
        ready = self.engine.process and self.engine.process.poll() is None
        self.state.setText('●   Qwen2.5 · 1.5B' if ready else ('○   Пауза' if stopped else '○   Нет связи'))
        self.state.setStyleSheet('color:#65C99A' if ready else 'color:#F0788B')
        self.notice.setText(job.error or ('Ответ остановлен. Модель загрузится при следующем запросе.' if stopped else ''))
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
            if job.error and not self.input.toPlainText():
                self.input.setPlainText(job.args[1])
            if not job.error and not stopped:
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
            self.pulse.stop()
            self.engine.interrupt()
            self.hide()
            event.ignore()
            return
        self.settings.setValue('geometry',self.saveGeometry())
        self.engine.stop()
        self.settings.sync()
        self.db.close()
        event.accept()

def main():
    os.umask(0o077)
    app = QApplication(sys.argv)
    app.setApplicationName('Luna')
    app.setDesktopFileName("luna-local")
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
