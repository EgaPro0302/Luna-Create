import json
from time import perf_counter
from .metrics import Trace, caption, current, span
from .provenance import history_for, complete_codes
from .config import FLASH, VERSION
import os, sys, html, logging
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import QSize, Qt, QThread, Signal, QTimer, QStandardPaths, QSettings
from PySide6.QtGui import QIcon, QTextDocument, QTextOption, QDesktopServices, QTextCursor
from .visuals import Orbit, fade, constellation, MotionButton
from .export import ExportJob
from .library import Library
from .projects import Board
from .transcript import Transcript
from .startup import Intro, preferences
from .audio import Sound
from .icons import icon
from .engine import Engine
from .selection import ConfirmList
from .instance import Instance
from .router import ASSETS
from .storage import database
from .dialogs import Memory, Files, Settings
from .config import DEFAULT_CONTEXT, CONTEXTS, MODEL, MAX_FILES
from .config import available_models, OUTPUT, public_name, model_label
from .documents import FORMATS
from .memory import COMMAND, remember

ICON = str(ASSETS/'luna.svg')
def label(text,name='hint'):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setObjectName(name)
    return w

def button(text,slot,name=''):
    w = MotionButton(text)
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
    pasted = Signal(object)

    def canInsertFromMimeData(self,data):
        return data.hasImage() or data.hasUrls() or super().canInsertFromMimeData(data)

    def insertFromMimeData(self,data):
        if data.hasImage() or data.hasUrls():
            self.pasted.emit(data)
        else:
            super().insertFromMimeData(data)

    composing = False

    def inputMethodEvent(self,event):
        self.composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self,event):
        if not self.composing and event.key() in (Qt.Key_Return,Qt.Key_Enter) and not event.modifiers():
            self.submit.emit()
        else:
            super().keyPressEvent(event)

class Job(QThread):
    permission = Signal(object)
    piece = Signal(str)
    preview = Signal(str)
    usage = Signal(int)
    progress = Signal(str,str)
    def __init__(self,engine,args=None):
        super().__init__()
        import uuid
        from threading import Event
        self.waiting=Event()
        self.paused=Event()
        self.changed=perf_counter()
        self.prefix_mode=''
        self.server_ready=None
        self.prefix=None
        self.trace = Trace()
        self.enqueued = perf_counter()
        self.request_id = uuid.uuid4().hex
        self.engine,self.args = engine,args
        self.error = self.source = ''
        self.cancelled = False
        self.outcome = "ok"
    @span("consent")
    def ask(self, action, path, value):
        from threading import Event
        request = dict(action=action,path=path,value=value,done=Event(),allowed=False)
        self.permission.emit(request)
        while not request['done'].wait(.1):
            if self.isInterruptionRequested():
                raise InterruptedError
        return request['allowed']

    def stopped(self):
        while self.paused.is_set():
            if self.isInterruptionRequested():
                return True
            self.msleep(25)
        return self.isInterruptionRequested()

    def run(self):
        token = current.set(self.trace)
        self.trace.request_id = self.request_id
        self.trace.queued = perf_counter()-self.enqueued
        try:
            if self.args is None:
                self.engine.start(self.isInterruptionRequested)
                self.server_ready=perf_counter()
                if self.prefix_mode:
                    from .prefix_lab import prepare
                    self.prefix=prepare(self.engine,self.prefix_mode,
                        lambda:self.waiting.is_set() or self.isInterruptionRequested())
            else:
                self.engine.preview = self.preview.emit
                self.engine.approve = self.ask
                def output(text):
                    if text.strip():
                        self.trace.token()
                    self.piece.emit(text)
                self.source = self.engine.answer(*self.args,output,self.usage.emit,self.stopped,self.progress.emit,request_id=self.request_id)
                self.outcome = getattr(self.engine,"outcome","ok")
        except ConfirmList as prompt:
            self.outcome='waiting'
            self.source='Уточнение'
            self.piece.emit(str(prompt))
        except InterruptedError:
            self.cancelled = True
        except Exception as exc:
            import httpx
            if self.cancelled:
                return
            if isinstance(exc,httpx.HTTPError):
                self.engine.stop()
                self.error = 'Сбой локальной модели. Проверь журнал действий перед повтором.'
                return
            logging.warning('Request failed: %s',type(exc).__name__)
            self.error = str(exc) if isinstance(exc,(ValueError,RuntimeError)) else 'Нет ответа от модели. Повторите запрос или запустите bash setup.sh для восстановления.'

        finally:
            current.reset(token)
            self.engine.preview = None
            self.engine.approve = None


class Window(QWidget):
    def __init__(self,folder):
        super().__init__()
        from .config import build_id
        self.setWindowTitle(f'Luna Astra {VERSION} · {(build_id() or "локальная сборка")[:12]}')
        self.setWindowIcon(QIcon(ICON))
        self.resize(1600,900)
        self.setMinimumSize(900,620)
        self.root = folder
        self.settings = QSettings(str(folder/'window.ini'),QSettings.IniFormat)
        self.sound=Sound(self)
        self.intro=None
        self.effects=preferences(self.settings)
        from .projects import projects
        saved = self.settings.value('project','')
        folder = next((p for p,_,_ in projects(self.root) if p.name==saved),folder)
        self.db = database(folder)
        if geo:=self.settings.value('geometry'):
            self.restoreGeometry(geo)
        self.folder = folder
        limit = self.settings.value('context',DEFAULT_CONTEXT,type=int)
        self.comparing = os.getenv('LUNA_COMPARE')=='1'
        default = available_models()[-1]
        model = self.settings.value('model',default)
        if not self.settings.contains('model'):
            self.settings.setValue('model',default)
        route = self.settings.value('route/'+folder.name,'')
        if route and route!='Авто':
            model = route
        elif route=='Авто' and model not in available_models():
            model = default
        if self.comparing:
            self.setWindowTitle(f'Luna {VERSION} · Сравнение моделей')
        self.engine = Engine(folder,limit if limit in CONTEXTS else DEFAULT_CONTEXT,
                             model,
                             self.settings.value('output',OUTPUT,type=int))
        from .thinking import normalize
        self.engine.thinking = normalize(self.settings.value('thinking','auto'))
        self.draw_timer = QTimer(self,interval=40,singleShot=True)
        self.draw_timer.timeout.connect(self.draw)
        self.pulse = QTimer(self,interval=320)
        self.pulse.timeout.connect(self.animate)
        self.frame = 0
        self.job = self.chat = self.path = None
        self.closing = False
        self.generation=0
        self.chat_keys={}
        self.pending_enter = None
        self.command_queue = []
        self.partial = ''
        self.stream_key = None
        self.history = []
        self.desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
        from .access import Access
        self.engine.access = Access(self.root)
        prefs = self.engine.access.settings()
        from .vision import NAME
        from .qwen35 import VISION,PROJECTOR,MODEL as four
        self.vision_choices = {NAME:public_name(NAME)}
        if all(c.path.is_file() and c.path.stat().st_size==c.size for c in (four,PROJECTOR)):
            self.vision_choices[VISION]=public_name(VISION)
        self.engine.vision_model = prefs.value('visionModel',list(self.vision_choices)[-1])
        if self.engine.vision_model not in self.vision_choices:
            self.vision_choices[self.engine.vision_model] = public_name(self.engine.vision_model)+" · недоступна"
        self.engine.tool_root = prefs.value('folder',self.desktop) or None
        self.engine.threads = (4 if prefs.value('autoThreads',True,type=bool)
                               else max(1,min(16,prefs.value('threads',6,type=int))))
        from .capture import ScreenCaptureManager
        manager = self.engine.screen = ScreenCaptureManager(self.engine.access)
        from .desktop import DesktopAgent
        self.engine.desktop = DesktopAgent(self.engine)
        self.engine.desktop.windows.track(self.engine.access.preset not in ('deny','read') and
            prefs.value('control',False,type=bool) and QApplication.platformName()=='wayland')
        from .resources import ResourceManager
        self.engine.resources = ResourceManager(self.engine)
        self.engine.resources.thread.start()
        self.idle_check=QTimer(self,interval=5000)
        self.idle_check.timeout.connect(self.trim_idle)
        self.idle_check.start()
        from .kit import Shell
        self.kit = Shell(self,Input,Transcript)
        self.input.pasted.connect(self.paste_attachment)
        from PySide6.QtGui import QShortcut
        self.diagnostic_once=False
        self.diagnostic_shortcut=QShortcut('Ctrl+Shift+F12',self)
        self.diagnostic_shortcut.activated.connect(self.diagnose_next)
        self.tasks_shortcut=QShortcut('Ctrl+Shift+J',self)
        self.tasks_shortcut.activated.connect(self.show_tasks)
        self.emergency_key=QShortcut('Ctrl+Shift+S',self)
        self.emergency_key.setContext(Qt.ApplicationShortcut)
        self.emergency_key.activated.connect(self.emergency)
        self.tasks_dialog=None
        self.transcripts=set()
        self.unsent = {}
        self.fit_hero()
        last = self.settings.value('chat/'+folder.name,self.settings.value('chat',0,type=int) if folder==self.root else 0,type=int)
        self.reload(last if self.db.execute('SELECT 1 FROM chats WHERE id=?',(last,)).fetchone() else None)
        self.input.setFocus()
        self.start(None)

    def trim_idle(self):
        if self.job or self.closing:
            return
        from .resources import GIB,memory
        available=self.engine.resources.load.available
        if available is None or available>=2*GIB or memory().get('MemAvailable',2*GIB)>=2*GIB:
            return
        # The GUI owns job creation. Do not wait for a server in the GUI thread.
        for server in (self.engine.vision,self.engine):
            if server and server.process and server.process.poll() is None and not server.serving:
                server.interrupt()
                if server is self.engine:
                    self.state.setText('○   Модель выгружена · мало памяти')
                break

    def toggle_sidebar(self):
        if self.engine.desktop.controller.busy or self.engine.screen.state=='Активно':
            self.sidebar.show()
            return
        self.sidebar.setVisible(self.sidebar.isHidden())
        self.kit.expanded = self.sidebar.isVisible()
        self.fit_hero()

    def window_prompt(self):
        if not self.input.toPlainText():
            self.input.setPlainText('Какие окна сейчас открыты?')
        self.input.setFocus()

    def permissions(self, show_screen=False):
        if self.job:
            return
        dialog = QDialog(self,windowTitle='Настройки Luna')
        from .vision import NAME, WEIGHTS
        from .file_tools import validate_root
        access = self.engine.access
        prefs = access.settings()
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.addWidget(label('Настройки','heading'))
        tabs = QTabWidget()
        layout.addWidget(tabs)
        general = QWidget()
        tabs.addTab(general,'Общие')
        sections = QVBoxLayout(general)
        for title,callback in [('Чат и оформление',self.options),('Модели и диагностика',self.model),
                               ('Библиотека',self.browse),('Память',self.memory),('Проекты и заметки',self.board),
                               ('Документы',self.attach),('Новый план',self.plan)]:
            def navigate(checked=False,fn=callback):
                dialog.reject()
                QTimer.singleShot(0,fn)
            sections.addWidget(button(title,navigate))
        sections.addStretch()
        files = QWidget()
        tabs.addTab(files,'Доступ')
        box = QVBoxLayout(files)
        preset = QComboBox(objectName='permissionPreset')
        for code,text in [('custom','Настроить вручную'),('all','Разрешить всё в выбранной папке, экран и управление'),
                          ('read','Только просмотр файлов и экрана'),('deny','Запретить инструменты')]:
            preset.addItem(text,code)
        preset.setCurrentIndex(max(0,preset.findData(prefs.value('preset','custom'))))
        box.addWidget(preset)
        box.addWidget(label('Корзина и системные разрешения KDE подтверждаются отдельно.'))
        root = self.engine.tool_root
        current = label(root or 'Автовыбор выключен')
        current.setWordWrap(True)
        box.addWidget(current)
        groups = {}
        for key,tool,title in [('list','list_directory','Список файлов и поиск по именам'),
                               ('read','read_file','Чтение содержимого и поиск по тексту'),
                               ('write','write_file','Создание, изменение и перемещение')]:
            field = QCheckBox(title)
            groups[key] = (field,tool)
            box.addWidget(field)
        box.addWidget(label('Отметь разрешения без повторного подтверждения.'))
        box.addWidget(label('Перенос в корзину всегда требует согласия.'))

        def choose(path,existing=False):
            nonlocal root
            root = path
            current.setText(path or 'Автовыбор выключен')
            for field,tool in groups.values():
                field.setEnabled(bool(path))
                field.setChecked(access.allows(path,tool))
                code = preset.currentData()
                if code!='custom' and not existing:
                    field.setChecked(bool(path) and (code=='all' or code=='read' and tool!='write_file'))
                    field.setEnabled(False)
        choose(root,existing=True)
        initial = {key:field.isChecked() for key,(field,_) in groups.items()}

        def select():
            path = QFileDialog.getExistingDirectory(dialog,'Выбрать папку',self.desktop)
            if path:
                choose(path)

        box.addWidget(button('Рабочий стол',lambda:choose(self.desktop)))
        box.addWidget(button('Выбрать папку…',select))
        box.addWidget(button('Отключить автовыбор и отозвать доступ к файлам',lambda:choose(None)))
        screen = QScrollArea()
        screen.setWidgetResizable(True)
        screen.setFrameShape(QFrame.NoFrame)
        contents = QWidget()
        screen.setWidget(contents)
        tabs.addTab(screen,'Экран')
        view = QVBoxLayout(contents)
        active = self.engine.vision
        state = 'запущена' if active and active.process and active.process.poll() is None else (
            'готова к загрузке' if all(p.is_file() for p,_ in WEIGHTS) else 'нужна установка')
        view.addWidget(label('Зрение · '+self.vision_choices[self.engine.vision_model]))
        if show_screen:
            tabs.setCurrentWidget(screen)
        manager = self.engine.screen
        indicator = label('')
        indicator.setWordWrap(True)
        view.addWidget(indicator)
        def refresh():
            indicator.setText('● '+manager.status_text)
        timer = QTimer(dialog,interval=150)
        timer.timeout.connect(refresh)
        timer.start()
        refresh()
        view.addWidget(label('После выбора в KDE захват идёт до остановки или выхода.'))
        source = QComboBox()
        source.addItems(['Монитор','Окно'])
        source.setCurrentIndex(1 if prefs.value('source',1,type=int)==2 else 0)
        selector = row(view)
        selector.addWidget(source)
        selector.addWidget(button('Сменить источник',lambda:connect_screen(True,True)))
        remember = QCheckBox('Запомнить доступ KDE между сеансами')
        remember.setChecked(prefs.value('screen',True,type=bool))
        view.addWidget(remember)
        observe = QCheckBox('Подключать экран при запуске Luna')
        observe.setChecked(prefs.value('observeOnStart',False,type=bool))
        view.addWidget(observe)
        fps, width = QSpinBox(), QSpinBox()
        for field,key,title,low,high,default in (
                (fps,'fps','Кадров в секунду · ',1,8,2),
                (width,'width','Максимальная ширина · ',480,1920,1920)):
            field.setRange(low,high)
            field.setPrefix(title)
            field.setValue(prefs.value(key,default,type=int))
            view.addWidget(field)
        eco = QCheckBox('Экономия · 1 кадр/с, до 640 × 480')
        eco.setChecked(prefs.value('eco',False,type=bool))
        view.addWidget(eco)
        from .vision import NAME
        from .qwen35 import VISION,PROJECTOR,MODEL as four
        vision_choice = QComboBox()
        vision_choice.addItem(public_name(NAME),NAME)
        if all(c.path.is_file() and c.path.stat().st_size==c.size for c in (four,PROJECTOR)):
            vision_choice.addItem(public_name(VISION),VISION)
        if vision_choice.findData(self.engine.vision_model)<0:
            vision_choice.addItem('Недоступна',self.engine.vision_model)
        vision_choice.setCurrentIndex(vision_choice.findData(self.engine.vision_model))
        view.addWidget(vision_choice)
        def save_screen():
            prefs.setValue('visionModel',vision_choice.currentData())
            prefs.setValue('observeOnStart',observe.isChecked())
            index = self.vision_picker.findData(vision_choice.currentData())
            self.vision_picker.setCurrentIndex(index)
            self.switch_vision(index)
            prefs.setValue('source',source.currentIndex()+1)
            prefs.setValue('screen',remember.isChecked())
            prefs.setValue('fps',fps.value())
            prefs.setValue('width',width.value())
            prefs.setValue('eco',eco.isChecked())
            if not remember.isChecked():
                prefs.remove('restore')
            prefs.sync()
        def connect_screen(retry,choose_new=False):
            if access.preset=='deny' or preset.currentData()=='deny':
                indicator.setText('Сначала разреши экран в разделе «Доступ» и сохрани настройки.')
                return
            save_screen()
            if retry:
                manager.reconnect(choose_new)
            else:
                manager.start(retry=True)
        def revoke():
            remember.setChecked(False)
            observe.setChecked(False)
            self.stop_observation()
            manager.stop(revoke=True)
        view.addWidget(label('Параметры захвата применяются при подключении.'))
        controls = row(view)
        controls.addWidget(button('Начать наблюдение',lambda: connect_screen(False)))
        controls.addWidget(button('Остановить',lambda: (observe.setChecked(False),self.stop_observation())))
        controls.addWidget(button('Подключиться снова',lambda: connect_screen(True)))
        view.addWidget(button('Отозвать сохранённое разрешение',revoke))
        threads = QSpinBox()
        threads.setRange(1,16)
        profile = QComboBox()
        for title,n in [('Экономичный',4),('Сбалансированный',6),('Производительный',8),('Вручную',0)]:
            profile.addItem(title+(f' · {n} пот.' if n else ''),n)
        profile.setCurrentIndex(max(0,profile.findData(prefs.value('cpuProfile',
            4 if prefs.value('autoThreads',True,type=bool) else 0,type=int))))
        view.addWidget(profile)
        threads.setValue(prefs.value('threads',6,type=int))
        def select_threads():
            threads.setDisabled(bool(profile.currentData()))
            if profile.currentData():
                threads.setValue(profile.currentData())
        select_threads()
        profile.currentIndexChanged.connect(select_threads)
        threads.setPrefix('Потоки CPU при следующей загрузке моделей  ·  ')
        view.addWidget(threads)
        view.addStretch()
        control = QWidget()
        tabs.addTab(control,'Управление')
        actions = QVBoxLayout(control)
        allow_control = QCheckBox('Запомнить разрешение на управление')
        allow_control.setChecked(prefs.value('control',False,type=bool))
        actions.addWidget(allow_control)
        for line in ('Alt+Tab и «альт таб» переключают окна через KWin.',
                     '«Покажи весь рабочий стол» временно убирает окна.',
                     'Для указателя и смены вкладки KDE запросит доступ отдельно.',
                     'Названия окон KWin запрашиваются при обзоре и выборе окна.',
                     'Команда «Останови управление» отзывает доступ.'):
            actions.addWidget(label(line))
        def revoke_control():
            allow_control.setChecked(False)
            self.engine.desktop.controller.revoke()
        actions.addWidget(button('Отозвать управление',revoke_control))
        actions.addStretch()
        journal = QPlainTextEdit(readOnly=True)
        journal.setPlainText('\n'.join(reversed(prefs.value('journal',[],type=list))) or 'Действий пока нет')
        tabs.addTab(journal,'Журнал')

        def apply_preset():
            code = preset.currentData()
            if code!='custom':
                for key,(field,_) in groups.items():
                    field.setChecked(bool(root) and (code=='all' or code=='read' and key!='write'))
                allow_control.setChecked(code=='all')
                observe.setChecked(code!='deny')
                remember.setChecked(code!='deny')
            else:
                choose(root)
                allow_control.setChecked(prefs.value('control',False,type=bool))
                observe.setChecked(prefs.value('observeOnStart',False,type=bool))
                remember.setChecked(prefs.value('screen',True,type=bool))
            for field,_ in groups.values():
                field.setEnabled(bool(root) and code=='custom')
            allow_control.setEnabled(code=='custom')
            observe.setEnabled(code!='deny')
        preset.currentIndexChanged.connect(apply_preset)
        if preset.currentData()!='custom':
            observe.setEnabled(preset.currentData()!='deny')
            for field,_ in groups.values():
                field.setEnabled(False)
            allow_control.setEnabled(False)
        def save():
            code = preset.currentData()
            changed = code!=access.preset or root!=self.engine.tool_root or any(
                initial[k]!=field.isChecked() for k,(field,_) in groups.items())
            connect = not prefs.value('observeOnStart',False,type=bool) or code!=access.preset
            try:
                if root and code!='deny':
                    validate_root(root)
                allowed = [key for key,(field,_) in groups.items() if field.isChecked()]
                if changed or code=='deny':
                    if allowed and root and code!='deny':
                        access.grant(root,allowed)
                    else:
                        access.revoke()
            except (OSError,ValueError):
                QMessageBox.warning(dialog,'Доступ','Выбери доступную личную папку без ссылок.')
                return
            prefs.setValue('preset',code)
            prefs.setValue('control',allow_control.isChecked() and code not in ('deny','read'))
            if code=='deny':
                revoke()
            elif code=='read':
                revoke_control()
            prefs.setValue('folder',root or '')
            prefs.setValue('cpuProfile',profile.currentData())
            prefs.setValue('autoThreads',profile.currentData()==4)
            prefs.setValue('threads',threads.value())
            save_screen()
            self.engine.desktop.windows.track(prefs.value('control',False,type=bool) and QApplication.platformName()=='wayland')
            self.engine.tool_root = root
            self.engine.threads = threads.value()
            if changed:
                self.engine.last_files.clear()
                self.engine.created_files.clear()
                self.engine.receipts.clear()
                self.engine.selections.clear()
                self.kit.files.clear()
            self.draw()
            if (connect and observe.isChecked() and code!='deny' and not manager.source
                    and access.decision('screen','luna') is not False):
                manager.start(retry=True)
            dialog.accept()

        from .panel26 import matrix,preferences
        matrix(self,tabs)
        preferences(self,tabs)
        layout.addWidget(button('Сохранить',save,'primary'))
        dialog.exec()
        dialog.deleteLater()

    def authorize(self, request):
        try:
            if self.engine.access.preset in ('deny','read'):
                return
            if self.sender()!=self.job or self.closing or self.job.cancelled:
                return
            dialog = QDialog(self,windowTitle='Разрешение Luna')
            dialog.resize(540,280)
            layout = QVBoxLayout(dialog)
            layout.addWidget(label(request['action'],'heading'))
            from .file_tools import ACTIONS
            overwrite = request['action']==ACTIONS['write_file']
            if overwrite:
                layout.addWidget(label('Прежнее содержимое файла будет полностью заменено.'))
            detail = QPlainTextEdit(readOnly=True)
            detail.setPlainText(request['path']+'\n\n'+request['value'])
            layout.addWidget(detail)
            layout.addWidget(label('Разрешение действует один раз. Ответ сохранится в чате.'))
            buttons = row(layout)
            buttons.addStretch()
            cancel = button('Отмена',dialog.reject)
            cancel.setDefault(True)
            buttons.addWidget(cancel)
            allow = button('Заменить' if overwrite else 'Разрешить',dialog.accept,'primary')
            allow.setAutoDefault(False)
            buttons.addWidget(allow)
            request['allowed'] = bool(dialog.exec())
        finally:
            request['done'].set()

    def launch(self,options=None):
        if not self.intro and (options is not None or self.effects['launch']):
            self.intro=Intro(self,options)

    def cue(self,name):
        if self.effects['uiAudio']:
            self.sound.play(name,self.effects['uiVolume'])

    def activity(self,mode):
        self.moon.state(mode,self.effects['reduce'])

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit_hero()

    def fit_hero(self):
        if hasattr(self,'kit'):
            self.kit.adjust()

    def dragEnterEvent(self,event):
        urls = event.mimeData().urls()
        if self.add.isEnabled() and urls and all(u.isLocalFile() for u in urls):
            event.acceptProposedAction()

    def paste_attachment(self,data):
        from PySide6.QtGui import QImage
        from PySide6.QtCore import QBuffer,QIODevice
        import tempfile
        if not self.add.isEnabled():
            return
        if data.hasUrls():
            if not all(u.isLocalFile() for u in data.urls()):
                self.input.insertPlainText(data.text())
                return
            return self.add_files([u.toLocalFile() for u in data.urls()])
        if len(self.paths())>=MAX_FILES:
            self.notice.setText('Можно прикрепить до шести файлов.')
            return
        image=QImage(data.imageData())
        if image.isNull() or image.width()*image.height()>20000000:
            self.notice.setText('Нужно изображение до 20 мегапикселей.')
            return
        buf=QBuffer()
        buf.open(QIODevice.WriteOnly)
        if not image.save(buf,'PNG') or buf.size()>20*1024**2:
            self.notice.setText('Не удалось подготовить PNG до 20 МиБ.')
            return
        try:
            folder=self.folder/'pasted'
            folder.mkdir(mode=0o700,exist_ok=True)
            if folder.is_symlink():
                raise OSError
            with tempfile.NamedTemporaryFile(dir=folder,prefix='Вставка-',suffix='.png',delete=False) as file:
                file.write(bytes(buf.data()))
            path=Path(file.name)
            st=path.stat()
            self.unsent[str(path)]=(st.st_dev,st.st_ino,st.st_ctime_ns)
        except OSError:
            self.notice.setText('Не удалось сохранить вставку в папке чата.')
            return
        self.add_files([str(path)])
        self.notice.setText('Вставка сохранена локально. До отправки её можно удалить крестиком.')

    def dropEvent(self,event):
        urls = event.mimeData().urls()
        if not self.add.isEnabled() or not urls or not all(u.isLocalFile() for u in urls):
            return
        if self.add_files([u.toLocalFile() for u in urls]):
            event.acceptProposedAction()

    def add_files(self,paths):
        files = list(dict.fromkeys(self.paths()+paths))
        if len(files)>MAX_FILES or any(Path(p).suffix.lower() not in FORMATS or not Path(p).is_file() for p in files):
            self.notice.setText('Выберите до шести поддерживаемых документов. Форматы указаны в разделе «Файлы».')
            return
        self.set_files(files)
        self.notice.clear()
        return True

    def next_match(self):
        if self.job:
            return
        q = self.find.text().strip()
        if not q:
            return
        self.filter_chats()
        if not self.list.currentItem() or self.list.currentItem().isHidden():
            item = next((self.list.item(i) for i in range(self.list.count()) if not self.list.item(i).isHidden()),None)
            if not item:
                return
            self.list.setCurrentItem(item)
        if self.view.find(q):
            return
        if self.count<len(self.history):
            self.count = len(self.history)
            self.draw()
        self.view.moveCursor(QTextCursor.Start)
        self.view.find(q)

    def filter_chats(self):
        query = self.find.text().strip().casefold()
        matches = set()
        if query:
            self.db.create_function('fold',1,lambda text:(text or '').casefold())
            matches = {r[0] for r in self.db.execute(
                'SELECT DISTINCT chat FROM messages WHERE instr(fold(body),?) OR instr(fold(source),?)',
                (query,query))}
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(bool(query and query not in item.data(Qt.UserRole+1).casefold()
                                and item.data(Qt.UserRole) not in matches))

    def reload(self,active=None):
        self.list.blockSignals(True)
        self.list.clear()
        from datetime import date as Calendar,timedelta
        today = Calendar.today()
        group = None
        for key,title,date,pinned in self.db.execute(
                'SELECT id,title,updated,id IN (SELECT chat FROM pins) AS pinned FROM chats '
                'ORDER BY pinned DESC,updated DESC,id DESC'):
            item = QListWidgetItem(title)
            day = date[:10] if date else ''
            section = ('Закреплённые' if pinned else 'Сегодня' if day==str(today) else
                       'Вчера' if day==str(today-timedelta(days=1)) else 'Ранее')
            if group is None:
                self.kit.today.setText(section)
            elif section!=group:
                item.setData(Qt.UserRole+2,section)
            group = section
            item.setData(Qt.UserRole,key)
            item.setData(Qt.UserRole+1,title)
            item.setToolTip(title+' · '+date)
            self.list.addItem(item)
            if pinned:
                item.setText('◆ '+item.text())

            if key==active:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.filter_chats()
        if not self.list.count():
            self.create()
        elif active is None:
            self.list.setCurrentRow(0)
        else:
            self.select(self.list.currentItem())

    def create(self):
        self.find.clear()
        if self.chat and not self.history and not self.paths() and not self.input.toPlainText():
            self.input.setFocus()
            self.cue("new")
            return
        with self.db:
            key = self.db.execute("INSERT INTO chats VALUES(NULL,'Новый диалог',datetime('now','localtime'))").lastrowid
        if self.chat:
            self.cue('new')
        self.reload(key)

    def save_draft(self):
        if self.chat:
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO drafts VALUES(?,?)',
                                (self.chat,self.input.toPlainText()))

    def select(self,item):
        if not item:
            return
        key = item.data(Qt.UserRole)
        if self.chat!=key:
            if hasattr(self,'demo'):
                self.demo.reject()
            self.kit.files.clear()
            self.count = 60
            self.save_draft()
            self.path = [r[0] for r in self.db.execute('SELECT path FROM attachments WHERE chat=? ORDER BY rowid',(key,))]
            self.states = {}
            self.show_files()
            self.chip.hide()
            draft = self.db.execute('SELECT text FROM drafts WHERE chat=?',(key,)).fetchone()
            self.input.setPlainText(draft[0] if draft else '')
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
        pinned = self.db.execute('SELECT 1 FROM pins WHERE chat=?',(self.chat,)).fetchone()
        pin = menu.addAction('Открепить' if pinned else 'Закрепить')
        rename = menu.addAction('Переименовать')
        delete = menu.addAction('Удалить диалог')
        action = menu.exec(self.list.mapToGlobal(point))
        if action==pin:
            with self.db:
                self.db.execute('DELETE FROM pins WHERE chat=?' if pinned else 'INSERT INTO pins VALUES(?)',(self.chat,))
            self.reload(self.chat)
        elif action==rename:
            title,ok = QInputDialog.getText(self,'Диалог','Название',text=item.data(Qt.UserRole+1))
            if ok and title.strip():
                with self.db:
                    self.db.execute('UPDATE chats SET title=? WHERE id=?',(title.strip()[:90],self.chat))
                self.reload(self.chat)
        elif action==delete and self.job:
            self.action()
            self.notice.setText('Дождись остановки ответа и повтори удаление.')
        elif action==delete and QMessageBox.question(self,'История','Удалить этот диалог целиком?')==QMessageBox.Yes:
            with self.db:
                self.db.execute('DELETE FROM chats WHERE id=?',(self.chat,))
            self.engine.forget_chat(self.chat)
            self.chat = None
            self.reload()

    def more(self):
        bar = self.view.verticalScrollBar()
        distance = bar.maximum()-bar.value()
        self.count += 60
        self.draw()
        bar.setValue(bar.maximum()-distance)

    def open_card(self,item):
        from .cards import open_document
        try:
            message = open_document(self.engine,item)
        except (ValueError,OSError) as exc:
            message = str(exc) if isinstance(exc,ValueError) else 'Документ недоступен.'
            self.draw()
        self.notice.setText(message)

    def draw(self):
        # The completed transcript does not change while tokens arrive.
        key = (self.chat,len(self.history),self.count,self.view.font().pointSize())
        if self.partial and self.stream_key==key and self.partial.startswith(self.rendered):
            bar = self.view.verticalScrollBar()
            follow = bar.maximum()-bar.value()<30
            addition = self.partial[len(self.rendered):]
            self.stream_cursor.insertText(addition)
            self.rendered = self.partial
            if follow:
                bar.setValue(bar.maximum())
            return
        finishing=self.stream_key is not None and not self.partial
        self.stream_key = None
        self.older.setVisible(len(self.history)>self.count)
        self.kit.transition("chat",int(bool(self.history)),.74)
        self.export_btn.setVisible(True)
        self.copy.setVisible(any(r=='assistant' for r,_,_ in self.history))
        messages = []
        cards = {}
        receipts = {mid:(root,path,revision) for mid,root,path,revision in self.db.execute(
            'SELECT message,root,path,revision FROM file_receipts JOIN messages ON message=messages.id '
            'WHERE chat=? ORDER BY message DESC LIMIT ?',(self.chat,self.count))}
        self.links = {}
        self.actions = {}
        evidence = dict(self.db.execute("""SELECT message,meta FROM evidence JOIN messages ON messages.id=message
            WHERE chat=? ORDER BY message DESC LIMIT ?""",(self.chat,self.count)))
        stats = dict(self.db.execute('SELECT id,data FROM messages LEFT JOIN response_metrics ON id=message '
                                     'WHERE chat=? ORDER BY id DESC LIMIT ?',(self.chat,self.count)))
        ids = reversed(stats)
        for mid,(role,text,source) in zip(ids,self.history[-self.count:]):
            user = role=='user'
            name = 'Ты' if user else 'Luna'
            color = '#e2c6ff' if user else '#c9bedf'
            output = [f'<span style="color:{color};font-size:13px;font-weight:600">{name}</span>']
            file_text = source in ('Источник · Точная математика','Источник · Локальные файлы','Источник · Рабочий стол')
            if not user and source=='Источник · Справка' and '\n\nДоступно сейчас\n' in text:
                output.append('<p>'+html.escape(text.split('\n\n')[0])+'</p>')
                from .capabilities import sections
                for i,title in enumerate(sections(self.engine)):
                    output.append(f'<p><a href="help:{i}">{title}</a></p>')
            elif not user and source=='Источник · Интернет':
                record = self.engine.web_sources.get((self.engine.folder,self.chat,self.engine.tool_root))
                from .web import active_urls
                allowed = active_urls(record)
                for line in text.splitlines():
                    safe = html.escape(line)
                    output.append(f'<p><a href="{safe}">{safe}</a></p>' if line in allowed else '<p>'+safe+'</p>')
            elif user or file_text or source in ('Источник · Параллельные задачи','Источник · Firefox · расширение','Источник · Проверка файла','Источник · Подборка по билету'):
                output.append('<p>'+html.escape(text).replace('\n','<br>')+'</p>')
            else:
                doc = QTextDocument()
                doc.setDefaultFont(self.view.font())
                doc.setMarkdown(text,QTextDocument.MarkdownNoHTML)
                from PySide6.QtGui import QTextTable
                for frame in doc.rootFrame().childFrames():
                    if isinstance(frame,QTextTable):
                        fmt=frame.format()
                        fmt.setCellPadding(6)
                        fmt.setCellSpacing(0)
                        fmt.setBorder(0.5)
                        fmt.setBorderCollapse(True)
                        frame.setFormat(fmt)
                output.append(doc.toHtml().split('<body',1)[1].split('>',1)[1].split('</body>')[0])
            if (not user and file_text and text.endswith('Чтобы раскрыть список, скажи «Покажи все».')
                    and mid==next(iter(stats)) and self.history[-1][1]==text):
                output.append('<p><a href="expand:next">Показать ещё</a> &nbsp; '
                              '<a href="expand:files">Раскрыть весь список</a></p>')
            if user:
                self.actions[mid] = text
                output.append(f'<p><a style="color:#b3a7ca;font-size:12px;text-decoration:none" href="edit:{mid}">Изменить</a> · '
                              f'<a style="color:#b3a7ca;font-size:12px;text-decoration:none" href="retry:{mid}">Повторить</a></p>')
            else:
                import re
                for block in re.findall(r"```[^\n]*\n(.*?)```",text,re.S):
                    key = len(self.links)
                    self.links[key] = block
                    output.append(f'<p><a style="color:#bb9ade" href="snippet:{key}">Копировать код</a></p>')
            if not user and source=='Источник · Точная математика' and ' = ' in text:
                key=len(self.links)
                self.links[key]=text
                output.append(f'<p><a style="color:#bb9ade" href="snippet:{key}">Копировать выражение</a></p>')
            if mid in receipts and not user:
                from .cards import Receipt,checked
                root,path,revision = receipts[mid]
                try:
                    item = Receipt(Path(root),path,tuple(json.loads(revision)))
                    preview = checked(self.engine,item,True)
                except (ValueError,TypeError,OSError):
                    output.append('<p>Предыдущая версия или нет доступа. Проверь файл заново.</p>')
                else:
                    output.append('<p style="color:#c9abed">Сохранено и проверено · '+
                                  html.escape(item.root.name+'/'+path)+f' · {item.revision[2]} Б</p>'+
                                  '<p>'+html.escape(preview).replace('\n','<br>')+'</p>')
                    cards[len(messages)] = lambda _,r=item:self.open_card(r)
            if mid in evidence:
                meta = json.loads(evidence[mid])
                for i,label,body in meta['extracts']:
                    path = meta['paths'][i]
                    key = len(self.links)
                    self.links[key] = (path,label,body,meta['files'])
                    title = html.escape(Path(path).name+' · '+label)
                    output.append(f'<p><a style="color:#ccaaff" href="source:{key}">{title}</a> '
                                  f'<span style="color:#a49bb4">{html.escape(body[:95])}</span></p>')
            elif source and not file_text:
                # Older vision receipts included internal identifiers. Leave stored data untouched.
                if not user:
                    source = re.sub(r' · Qwen[\w.-]+ · Q4_K_M(?= · (?:зрение|текст))','',source)
                output.append('<p style="color:#B6AFC4;font-size:13px">'+html.escape(source).replace('\n','<br>')+'</p>')
            metric = ''
            if not user and stats.get(mid):
                data = json.loads(stats[mid])
                metric = caption(data)
                if data.get('first_draw') is not None:
                    metric+=f" · первый вывод {data['first_draw']:.2f} с"
                if data.get('frames'):
                    last=data['frames'][-1]
                    if 'received' in last and 'sampled' in last:
                        metric+=f" · доставка кадра {1000*max(0,last['received']-last['sampled']):.0f} мс"
                output.append('<p style="color:#aaa8bd;font-size:12px">'+html.escape(metric)+'</p>')
            longest = max((self.view.fontMetrics().horizontalAdvance(line[:180]) for line in text.splitlines()),default=0)
            ideal = 10000 if source or not user and ('|' in text or '```' in text) else max(255 if user else 160,longest+75)
            if metric:
                ideal = max(ideal,self.view.fontMetrics().horizontalAdvance(metric)+50)
            messages.append((not user,''.join(output),ideal))
        bar = self.view.verticalScrollBar()
        follow = bar.maximum()-bar.value()<30 or (not self.partial and not finishing)
        position = bar.value()
        if self.partial:
            messages.append((True,'<b style="color:#c9bedf">Luna</b><!--stream-->',10000))
        self.stream_cursor = self.view.render(messages,self.partial,cards)
        if self.partial and self.job and self.job.trace.first_draw is None:
            self.view.paint_trace=self.job.trace
            self.job.trace.first_draw = perf_counter()-self.job.trace.start
        self.kit.requests.refresh()
        if self.partial:
            self.stream_key = (self.chat,len(self.history),self.count,self.view.font().pointSize())
            self.rendered = self.partial
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum() if follow else position)

    def link(self,url):
        if url.scheme()=='help' and url.path() in ('0','1','2','3'):
            from .capabilities import sections
            title,body=list(sections(self.engine).items())[int(url.path())]
            QMessageBox.information(self,title,body)
            return
        if url.toString() in ('expand:files','expand:next'):
            if self.job or self.paths() or self.input.toPlainText().strip():
                self.notice.setText('Заверши запрос и сохрани черновик перед раскрытием списка.')
                return
            self.input.setPlainText('Покажи ещё' if url.path()=='next' else 'Раскрой список')
            self.send()
            return
        if url.scheme() in ('https','http'):
            from .web import mode,safe_url,active_urls
            record=self.engine.web_sources.get((self.engine.folder,self.chat,self.engine.tool_root))
            if mode(self.engine.access) not in ('ask','auto'):
                self.notice.setText('Интернет выключен.')
            elif url.toString() not in active_urls(record) or not safe_url(url.toString()):
                self.notice.setText('Ссылка не подтверждена текущим списком источников.')
            elif not self.job and not self.paths() and not self.input.toPlainText().strip():
                self.input.setPlainText('Открой сайт '+url.toString())
                self.send()
            else:
                self.notice.setText('Заверши запрос и сохрани черновик перед открытием страницы.')
            return
        if url.scheme() in ('edit','retry') and url.path().isdigit() and not self.job:
            key = int(url.path())
            if key in self.actions:
                self.branch(key,url.scheme()=='retry')
            return
        if url.scheme()=='snippet' and url.path().isdigit():
            block = self.links.get(int(url.path()))
            if isinstance(block,str):
                QApplication.clipboard().setText(block)
            return
        if url.scheme()!='source' or not url.path().isdigit():
            return
        data = self.links.get(int(url.path()))
        if not isinstance(data,tuple):
            return
        path,label,body,files = data
        from .provenance import revision
        try:
            current = revision([path])
            matches = all(files.get(k)==v for k,v in current.items())
        except OSError:
            matches = False
        if matches and Path(path).suffix.lower()=='.pdf':
            from .viewer import Viewer
            dialog = Viewer(self,path,int(label.split()[1]),body)
            dialog.exec()
            dialog.deleteLater()
        else:
            title = label if matches else label+' · оригинал изменён или недоступен'
            box = QMessageBox(self)
            box.setWindowTitle(title)
            box.setTextFormat(Qt.PlainText)
            box.setText(body)
            box.setTextInteractionFlags(Qt.TextSelectableByMouse)
            box.exec()

    def branch(self,key,retry):
        question = self.actions[key]
        if not retry:
            question,ok = QInputDialog.getMultiLineText(self,'Новая ветка','Изменить запрос. Исходный диалог сохранится.',question)
            if not ok or not question.strip():
                return
        old = self.chat
        with self.db:
            new = self.db.execute("INSERT INTO chats VALUES(NULL,?,datetime('now','localtime'))",
                ('Ветка · '+question[:38],)).lastrowid
            for role,body,src,meta in self.db.execute("""SELECT role,body,source,meta FROM messages
                    LEFT JOIN evidence ON message=id WHERE chat=? AND id<? ORDER BY id""",(old,key)).fetchall():
                mid = self.db.execute('INSERT INTO messages VALUES(NULL,?,?,?,?)',(new,role,body,src)).lastrowid
                if meta:
                    self.db.execute('INSERT INTO evidence VALUES(?,?)',(mid,meta))
            self.db.execute('INSERT INTO attachments SELECT ?,path FROM attachments WHERE chat=?',(new,old))
        self.find.clear()
        self.reload(new)
        self.input.setPlainText(question)
        self.send()

    def export_chat(self):
        if self.export_job or self.job or not self.history:
            return
        path,kind = QFileDialog.getSaveFileName(self,'Экспорт диалога','Luna',
            'Markdown (*.md);;PDF (*.pdf)',options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        ext = '.pdf' if 'pdf' in kind.lower() else '.md'
        if not path.lower().endswith(ext):
            path += ext
        if Path(path).exists() and QMessageBox.question(self,'Экспорт',
                f'Заменить файл {path}?',QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
            return
        self.export_btn.setEnabled(False)
        self.export_job = ExportJob(self,path,self.title.toolTip(),self.history)
        self.export_job.finished.connect(self.export_done)
        self.export_job.start()

    def export_done(self):
        if not self.export_job or self.sender() is not self.export_job:
            return
        job,self.export_job = self.export_job,None
        self.export_btn.setEnabled(not self.job)
        self.notice.setStyleSheet('color:#f5a6b6' if job.error else 'color:#9bc9b7')
        self.notice.setText(job.error or 'Диалог сохранён · '+Path(job.args[0]).name)
        job.deleteLater()
        if self.closing:
            self.close()

    def copy_last(self):
        for role,text,source in reversed(self.history):
            if role=='assistant':
                if source=='Источник · Точная математика':
                    text = text.rsplit('Ответ: ',1)[-1].rsplit(' = ',1)[-1]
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
            self.set_files(dialog.selected)
            self.input.setFocus()
        dialog.deleteLater()

    def set_files(self,paths):
        if set(map(str,paths))-set(self.paths()):
            self.cue('open')
            if not self.effects['reduce']:
                fade(self.tray)
        removed = set(self.paths())-set(map(str,paths))
        self.path = list(dict.fromkeys(map(str,paths)))
        self.states = {}
        with self.db:
            self.db.execute('DELETE FROM attachments WHERE chat=?',(self.chat,))
            self.db.executemany("INSERT OR IGNORE INTO catalog(path,collection,category) VALUES(?,'','')",[(p,) for p in self.path])
            self.db.executemany('INSERT INTO attachments VALUES(?,?)',[(self.chat,p) for p in self.path])
        for name in removed:
            stamp=self.unsent.pop(name,None)
            if not stamp or self.db.execute('SELECT 1 FROM attachments WHERE path=?',(name,)).fetchone():
                continue
            path=Path(name)
            try:
                st=path.lstat()
                if stamp==(st.st_dev,st.st_ino,st.st_ctime_ns):
                    path.unlink()
                    with self.db:
                        self.db.execute('DELETE FROM catalog WHERE path=?',(name,))
            except OSError:
                self.notice.setText('Вложение снято. Локальная копия осталась в папке чата.')
        self.chip.hide()
        self.show_files()

    def file_status(self,path,state):
        if isinstance(self.sender(),Job) and self.sender()!=self.job:
            return
        if self.job:
            self.job.changed=perf_counter()
        if not path:
            self.phase = state
            self.animate()
            return
        self.phase = state
        self.animate()
        self.states[path] = state
        self.show_files()

    def show_files(self):
        paths = self.paths()
        self.tray.clear()
        self.tray.setVisible(bool(paths))
        self.tray.setFixedHeight(min(3,len(paths))*38+4)
        self.fit_hero()
        for path in paths:
            item = QListWidgetItem(self.tray)
            panel = QWidget()
            line = QHBoxLayout(panel)
            line.setContentsMargins(6,0,4,0)
            ext = Path(path).suffix[1:].upper()
            if path in self.unsent:
                from PySide6.QtGui import QPixmap
                thumb=QLabel()
                thumb.setPixmap(QPixmap(path).scaled(32,32,Qt.KeepAspectRatio,Qt.SmoothTransformation))
                line.addWidget(thumb)
            else:
                line.addWidget(label(ext,'tag'))
            title = label(Path(path).name,'hint')
            title.setToolTip(str(path))
            title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
            line.addWidget(title,1)
            line.addWidget(label(self.states.get(path,'Прикреплён')))
            if len(paths)>1:
                only = button('Только этот',lambda _,p=path:self.set_files([p]),'only')
                only.setToolTip('Открепить остальные файлы от диалога')
                line.addWidget(only)
            remove = button('×',lambda _,p=path:self.set_files([f for f in self.paths() if f!=p]),'remove')
            remove.setToolTip('Открепить от этого диалога')
            line.addWidget(remove)
            item.setSizeHint(panel.sizeHint().expandedTo(QSize(0,38)))
            self.tray.setItemWidget(item,panel)

    def excerpts(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('Luna · Фрагменты последнего запроса')
        dialog.resize(720,520)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(self.engine.excerpts)
        layout.addWidget(view)
        layout.addWidget(button('Закрыть',dialog.accept,'primary'))
        dialog.exec()
        dialog.deleteLater()

    def analyze(self):
        self.attach()
        if self.path:
            self.input.setPlainText('Выдели главное в документе.')

    def plan(self):
        self.input.setPlainText('Помоги составить план на неделю. Сначала уточни мои цели.')
        self.input.setFocus()

    def refresh_project(self):
        from .projects import projects
        for path,name,desc in projects(self.root):
            if path==self.folder:
                self.project.setText('  '+self.project.fontMetrics().elidedText(name,Qt.ElideRight,155))
                self.project.setToolTip('Проекты, заметки и задачи · '+desc)

    def find_all(self):
        if self.job or self.export_job:
            self.notice.setText('Дождись завершения текущей операции.')
            return
        from .finder import Finder,open_result
        dialog = Finder(self)
        if dialog.exec() and dialog.selection:
            open_result(self,dialog.selection,dialog.query.text().strip())
        dialog.deleteLater()

    def board(self):
        if not self.job and not self.export_job:
            dialog = Board(self)
            dialog.exec()
            dialog.deleteLater()

    def browse(self):
        dialog = Library(self)
        if dialog.exec() and dialog.selected:
            self.set_files(self.paths()+[dialog.selected])
            self.input.setFocus()
        dialog.deleteLater()

    def memory(self):
        dialog = Memory(self)
        dialog.exec()
        dialog.deleteLater()

    def stop_observation(self):
        prefs = self.engine.access.settings()
        prefs.setValue('observeOnStart',False)
        self.engine.screen.stop()

    def observe_on_start(self):
        prefs = self.engine.access.settings()
        if (prefs.value('observeOnStart',False,type=bool) and
                prefs.value('preset','custom')!='deny' and not self.closing):
            self.engine.screen.start()

    def switch_vision(self,index):
        if self.job or index<0:
            return
        model = self.vision_picker.itemData(index)
        self.engine.access.settings().setValue('visionModel',model)
        if self.engine.vision_model!=model:
            self.engine.vision_model=model
            self.engine.screen.analysis=None
            if self.engine.vision:
                self.engine.vision.close()
                self.engine.vision=None

    def sync_picker(self):
        names = {key:public_name(key) for key in available_models()}
        self.model_picker.clear()
        self.model_picker.addItem('Авто','Авто')
        for name in names:
            self.model_picker.addItem(names[name],name)
            self.model_picker.setItemData(self.model_picker.count()-1,
                names[name],Qt.ToolTipRole)
        route = self.settings.value('route/'+self.folder.name,'')
        index = self.model_picker.findData(route or self.settings.value('model',self.engine.model))
        if index<0:
            missing = route or self.settings.value('model',self.engine.model)
            self.model_picker.addItem(public_name(missing)+' · недоступна',missing)
            index = self.model_picker.count()-1
        self.model_picker.setCurrentIndex(index)

    def switch_thinking(self,index):
        picker=self.thinking_picker
        if self.job or index<0:
            picker.setCurrentIndex(picker.findData(self.engine.thinking))
            return
        from .thinking import normalize
        self.engine.thinking=normalize(picker.itemData(index))
        self.settings.setValue('thinking',self.engine.thinking)
        self.settings.sync()
        self.input.setFocus()

    def switch_model(self,index):
        if self.job or index<0:
            return
        model = self.model_picker.itemData(index)
        if model=='Авто':
            self.settings.setValue('route/'+self.folder.name,'Авто')
            self.settings.sync()
            return
        self.settings.setValue('model',model)
        self.settings.setValue('route/'+self.folder.name,'')
        self.settings.sync()
        self.engine.interrupt()
        self.engine.model = model
        self.start(None)

    def model(self):
        from .control import Control
        dialog = Control(self)
        dialog.exec()
        self.sync_picker()
        dialog.deleteLater()

    def options(self):
        dialog = Settings(self)
        if not self.effects['reduce']:
            fade(dialog)
        accepted=dialog.exec()
        if dialog.preview:
            self.launch(dialog.values())
        elif accepted:
            self.effects=dialog.values()
            for key,value in self.effects.items():
                self.settings.setValue('effects/'+key,value)
            self.activity('idle')
            size = dialog.size.value()
            self.settings.setValue('size',size)
            self.settings.setValue('model',dialog.model.currentData())
            self.settings.setValue('output',int(dialog.output.currentText()))
            self.settings.setValue('context',int(dialog.context.currentText()))
            self.settings.setValue('previous',dialog.previous.isChecked())
            prefs = self.engine.access.settings()
            if (prefs.value('internet','ask')!=dialog.internet.currentData()
                    or prefs.value('searxng','')!=dialog.searxng.text().strip()):
                self.engine.web_sources.clear()
            prefs.setValue('searxng',dialog.searxng.text().strip())
            prefs.setValue('internet',dialog.internet.currentData())
            prefs.sync()
            self.settings.setValue('route/'+self.folder.name,dialog.route.currentData())
            self.settings.setValue('memory',dialog.memory.isChecked())
            self.settings.setValue('notes',dialog.notes.isChecked())
            self.settings.sync()
            self.sync_picker()
            chosen = self.model_picker.currentData()
            self.engine.output=int(dialog.output.currentText())
            context=int(dialog.context.currentText())
            if context!=self.engine.requested or (chosen!='Авто' and chosen!=self.engine.model):
                self.engine.interrupt()
                self.engine.requested=context
                if chosen!='Авто':
                    self.engine.model=chosen
                self.start(None)
            self.view.setStyleSheet(f'font:{size}pt Inter;background:transparent;border:0;padding:0')
            self.draw()
        dialog.deleteLater()

    def animate(self):
        if not self.job or self.job.cancelled:
            return
        mins,secs = divmod(int(perf_counter()-self.job.trace.start),60)
        text = self.phase if self.job.args else 'Загрузка модели'
        if self.job.paused.is_set():
            text='Пауза · продолжить или остановить'
        elif self.job.args and perf_counter()-self.job.changed>=10 and not self.partial:
            text='Ожидаю · '+text
        self.state.setText(f'{mins:02}:{secs:02}  ·  '+text)
        self.fit_hero()

    def set_usage(self,n):
        if isinstance(self.sender(),Job) and self.sender()!=self.job:
            return
        if self.job and self.job.args:
            self.usage.setToolTip(self.engine.intent+' · '+public_name(self.engine.model))
        self.used = n
        limit = self.engine.limit
        self.usage.setText(f'{n} / {limit}  ·  {n/limit:.0%}')
        self.meter.setRange(0,limit)
        self.meter.setValue(n)

    def enter_scope(self):
        prefs = self.engine.access.settings()
        grants = tuple(prefs.value(k) for k in (
            'control', 'internet', 'ordinary', 'fileGroups', 'prefs/browser', 'searxng'))
        return (self.folder, self.chat, self.engine.model, self.engine.tool_root,
                self.engine.access.generation, self.engine.access.preset, grants,
                self.model_picker.currentData(), self.engine.thinking, self.engine.vision_model, tuple(self.paths()),
                self.input.document().revision(), self.input.toPlainText())

    def defer_enter(self, started):
        if os.getenv('LUNA_NO_QUEUE') == '1' or self.paths():
            self.notice.setText('Черновик сохранён. Отправь после загрузки.')
            return
        self.pending_enter = (self.job.request_id, self.enter_scope(), started)
        self.kit.send_icon(True)
        self.go.setEnabled(True)
        self.notice.setText('Запрос в очереди. Нажми Стоп для отмены.')
        self.fit_hero()

    def enqueue_command(self, text, started):
        """Queue explicit standalone commands only, never consent or a follow-up."""
        import re
        from .applications import CATALOG
        from .memory import SECRET
        if self.paths() or os.getenv('LUNA_NO_QUEUE')=='1' or len(text)>160 or SECRET.search(text):
            return False
        q=text.casefold().strip(' !?.')
        fact=re.fullmatch(r'(?:покажи|перечисли|назови) (?:открытые (?:окна|программы|вкладки)|предпочтения)|'
                          r'самодиагностика|диагностика инструментов|какая у тебя модель|'
                          r'(?:найди|поищи) файлы (?:с именем )?[\w-]{2,52}',q)
        app=re.fullmatch(r'(?:открой|запусти) ([\w -]+)',q)
        if not fact and not (app and (app[1] in ('браузер','файловый менеджер') or
                                      any(app[1] in names for names in CATALOG.values()))):
            return False
        if len(self.command_queue)>=10:
            self.notice.setText('В очереди уже 10 запросов. Черновик сохранён.')
            return True
        self.command_queue.append((self.enter_scope()[:-2],text,started))
        self.input.clear()
        self.save_draft()
        self.notice.setText(f'В очереди {len(self.command_queue)}. Стоп отменит всю очередь.')
        return True

    def drain_commands(self, job):
        scope,text,entered=self.command_queue[0]
        if (job.cancelled or job.error or job.outcome!='ok' or self.intro or
                self.input.toPlainText() or scope!=self.enter_scope()[:-2] or
                perf_counter()-entered>90):
            count=len(self.command_queue)
            self.command_queue.clear()
            self.notice.setText(f'Очередь остановлена. Не запущено запросов · {count}.')
            return
        self.command_queue.pop(0)
        self.input.setPlainText(text)
        self.send(queued_at=entered)
        if not self.job:
            self.command_queue.clear()

    def emergency(self):
        self.command_queue.clear()
        self.engine.desktop.controller.stop.set()
        if self.pending_enter or (self.job and self.job.args and not self.job.cancelled):
            self.action()
        dialog=QApplication.activeModalWidget()
        if dialog and dialog.windowTitle()=='Разрешение Luna':
            dialog.reject()
        if hasattr(self,'demo'):
            self.demo.hide()
        if not self.job:
            from .choices26 import clear_pending
            key=self.folder,self.chat,self.engine.tool_root
            state=self.engine.dialogue.state(key)
            clear_pending(self.engine,state)
            self.engine.dialogue.forget(self.folder,self.chat)
            if 'undo26' in state:
                self.engine.dialogue.state(key)['undo26']=state['undo26']

    def pause_task(self,pause):
        if self.job and self.job.args and not self.job.cancelled:
            if pause:
                self.job.paused.set()
            else:
                self.job.paused.clear()
            self.animate()

    def action(self):
        self.command_queue.clear()
        if self.pending_enter:
            self.pending_enter = None
            self.kit.send_icon(False)
            self.notice.setText('Отправка отменена. Черновик сохранён.')
            return
        if self.job and self.job.args is None:
            self.send()
            return
        if self.job:
            self.job.cancelled = True
            self.job.trace.cancel_at=perf_counter()-self.job.trace.start
            self.job.requestInterruption()
            self.pulse.stop()
            self.engine.cancel_request()
            self.go.setEnabled(False)
            self.state.setText('Останавливаю…')
        else:
            self.send()

    def show_tasks(self):
        if self.tasks_dialog and self.tasks_dialog.isVisible():
            self.tasks_dialog.raise_()
            return
        from .config import build_id
        panel=self.tasks_dialog=QDialog(self)
        panel.setWindowTitle('Задачи Luna')
        panel.setAttribute(Qt.WA_DeleteOnClose)
        panel.finished.connect(lambda _:setattr(self,'tasks_dialog',None))
        panel.resize(790,420)
        layout=QVBoxLayout(panel)
        layout.addWidget(QLabel(f'Luna {VERSION} · {(build_id() or "локальная сборка")[:16]}'))
        activity=QLabel()
        activity.setTextFormat(Qt.PlainText)
        activity.setWordWrap(True)
        layout.addWidget(activity)
        rows=[]
        for _ in range(3):
            line=QHBoxLayout()
            label=QLabel()
            label.setTextFormat(Qt.PlainText)
            line.addWidget(label,1)
            button=QPushButton('Остановить')
            line.addWidget(button)
            layout.addLayout(line)
            rows.append((label,button))
        from .panel26 import controls
        steps=controls(self,layout)
        layout.addStretch()
        diagnosis=QPushButton('Диагностика следующего запроса · Ctrl+Shift+F12')
        diagnosis.clicked.connect(self.diagnose_next)
        layout.addWidget(diagnosis)
        def refresh():
            steps()
            diagnosis.setEnabled(not self.job)
            activity.setText(self.phase if self.job else self.usage.text() or 'Нет активных задач')
            tasks=getattr(self.engine,'tasks',None)
            items=tasks.snapshot() if tasks and getattr(tasks,'scope',None)==(self.folder,self.chat) else []
            for i,(label,button) in enumerate(rows):
                label.setVisible(i<len(items))
                if i>=len(items):
                    button.hide()
                    continue
                name,state,running=items[i]
                label.setText(name+' · '+state)
                button.setVisible(running)
                if running and button.property('target')!=id(tasks):
                    if button.property('target') is not None:
                        button.clicked.disconnect()
                    button.setProperty('target',id(tasks))
                    button.clicked.connect(lambda _,t=tasks,n=name:t.cancel(n))
        refresh()
        timer=QTimer(panel,interval=180)
        timer.timeout.connect(refresh)
        timer.start()
        panel.show()

    def diagnose_next(self):
        if not self.job:
            self.diagnostic_once=not self.diagnostic_once
            self.notice.setText('Диагностика следующего запроса включена.' if self.diagnostic_once else '')

    def transcript_final(self,event_id,text,final=True):
        # A future speech adapter may only forward a confirmed text event.
        if not final or not isinstance(text,str) or not text.strip() or len(text)>4000:
            return False
        if not isinstance(event_id,str) or not 1<=len(event_id)<=128 or event_id in self.transcripts:
            return False
        if self.intro or self.input.toPlainText().strip() or self.paths() or len(self.transcripts)>=4096:
            return False
        if self.job and text.strip().casefold() not in ('стоп','останови всё','останови все'):
            return False
        self.transcripts.add(event_id)
        self.input.setPlainText(text)
        self.send()
        return True

    def send(self, *, queued_at=None):
        started = perf_counter() if queued_at is None else queued_at
        q = self.input.toPlainText().strip()
        if not q and self.paths():
            q = 'Выдели главное в прикреплённых документах.'
        if self.job and self.job.args and not self.job.cancelled and q:
            from .intent26 import normalize
            cmd=normalize(q).strip(' !.').casefold()
            if cmd in ('стоп','останови всё','останови все','останови поиск','отмена','стоп поиск'):
                self.input.clear()
                self.emergency()
                return
            if cmd in ('пауза','продолжи','продолжить','продолжай'):
                self.input.clear()
                self.pause_task(cmd=='пауза')
                return
            if not self.paths() and len(q)<500:
                from .arithmetic import answer
                from .capabilities import local_clock,identify,describe
                reply=answer(q) or local_clock(q)
                if identify(q)=='help':
                    reply=describe(self.engine,'help')
                if reply:
                    with self.db:
                        self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,'')",(self.chat,q))
                        self.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,'Справка')",(self.chat,reply))
                    self.history.extend([('user',q,''),('assistant',reply,'Справка')])
                    self.input.clear()
                    self.save_draft()
                    self.draw()
                    return
            if self.enqueue_command(q,started):
                return
            self.notice.setText('Задача выполняется. Черновик сохранён. Пауза и Стоп доступны в Ctrl+Shift+J.')
            return
        if self.pending_enter:
            if q.casefold().strip(' !.') in ('стоп','отмена'):
                self.action()
            return
        if self.job and self.job.cancelled and q.casefold().strip(' !.') in ('стоп','останови всё','останови все'):
            self.input.clear()
            return
        if self.job and self.job.cancelled and q and not self.intro:
            self.defer_enter(started)
            return
        if self.job and self.job.args is None and q:
            self.job.waiting.set()
            if self.job.prefix_mode in ('C','idle') and self.job.server_ready:
                self.engine.cancel_request()
        if self.job and self.job.args is None and q and self.paths() and not self.intro:
            self.notice.setText('Вложения и черновик сохранены. Отправь после загрузки.')
            return
        if self.job and self.job.args is None and q and not self.paths() and not self.intro:
            # Warm-up owns the server. Only pure, synchronous local answers can bypass it.
            from .arithmetic import answer
            from .capabilities import identify,describe
            reply=answer(q)
            label='Точная математика'
            if identify(q)=='help':
                reply=describe(self.engine,'help')
                label='Справка'
            if reply:
                key=(self.engine.folder,self.chat,self.engine.tool_root)
                self.engine.order_prompts.pop(key,None)
                self.engine.topic_prompts.pop(key,None)
                with self.db:
                    self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,'')",(self.chat,q))
                    self.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,?)",(self.chat,reply,'Источник · '+label))
                self.input.clear()
                self.save_draft()
                self.reload(self.chat)
            else:
                self.defer_enter(started)
                # Give local actions priority over speculative model warm-up.
                import re
                from .intent26 import normalize
                if self.pending_enter and re.match(r'^(?:открой|запусти|включи|найди файл|покажи файлы|потише|пауза)\b',normalize(q),re.I):
                    self.job.requestInterruption()
            return
        if self.job or self.intro or not q:
            return
        import re
        material = re.fullmatch(r'(?:создай\s+)?(заметк[ау]|задач[ау])\s*:\s*(.+)',q,re.I|re.S)
        if material:
            kind = 'Задача' if material[1].casefold().startswith('задач') else 'Заметка'
            body = material[2].strip()
            title = body.splitlines()[0][:80]
            with self.db:
                key = self.db.execute("INSERT INTO materials VALUES(NULL,?,?,?,'',0)",
                                      (kind,title,body)).lastrowid
                row = [kind,title,body,'',0,'','',0]
                self.db.execute('INSERT INTO revisions(material,snapshot) VALUES(?,?)',
                                (key,json.dumps(row,ensure_ascii=False)))
            self.input.clear()
            self.save_draft()
            self.notice.setText(f'{kind} сохранена в текущем проекте')
            self.notice.setStyleSheet('color:#9bc9b7')
            return
        forget = re.fullmatch(r'(?:забудь факт|удали из памяти)[ :,]+(.+)',q,re.I)
        if forget:
            from .memory import facts,canonical
            wanted = canonical(forget[1].strip(' «»"'))
            matches = [(key,body) for key,_,body in facts(self.db) if canonical(body)==wanted]
            if len(matches)!=1:
                self.notice.setText('Укажи точный текст одной записи из раздела «Память».')
                return
            key,body = matches[0]
            confirm = QMessageBox(QMessageBox.Question,'Память',
                'Удалить этот факт и историю его правок? Текст прежних диалогов сохранится.\n\n'+body,
                QMessageBox.Yes|QMessageBox.No,self)
            confirm.setTextFormat(Qt.PlainText)
            confirm.setDefaultButton(QMessageBox.No)
            if confirm.exec()==QMessageBox.Yes:
                with self.db:
                    removed = self.db.execute('DELETE FROM facts WHERE id=? AND body=?',(key,body)).rowcount
                self.input.clear()
                self.save_draft()
                self.notice.setText('Факт удалён.' if removed else 'Запись изменилась. Проверь память.')
            return
        command = None if re.match(r'^запомни[:,]? (?:мой )?(?:браузер|порядок файлов)\b',q,re.I) else COMMAND.match(q)
        if command:
            try:
                category = remember(self.db,command.group(1),self.chat)
            except ValueError as exc:
                self.notice.setText(str(exc))
                return
            self.input.clear()
            self.save_draft()
            self.notice.setText(f'Память · {category} · сохранено')
            self.notice.setStyleSheet('color:#9bc9b7')
            return
        scope = (self.chat,self.settings.value('previous',True,type=bool) and not self.title.toolTip().startswith('Ветка · '))
        scope += ('Авто', self.settings.value('route/'+self.folder.name,''),
                  self.settings.value('model',MODEL),self.settings.value('memory',True,type=bool),
                  self.settings.value('notes',True,type=bool))
        chosen = scope[3] or scope[4]
        if chosen!='Авто' and chosen not in available_models():
            self.sync_picker()
            self.save_draft()
            self.notice.setText(public_name(chosen)+' недоступна. Выбор и черновик сохранены.')
            return
        for name in self.paths():
            self.unsent.pop(name,None)
        history_start=perf_counter()
        args = (history_for(self.db,self.chat),q,self.paths(),scope)
        history_end=perf_counter()
        from .core import analyze
        active = analyze(q,self.paths(),args[0],scope[2])
        source = ', '.join(Path(p).name for p in active.paths)
        with self.db:
            if not self.history and self.list.currentItem().data(Qt.UserRole+1)=='Новый диалог':
                from .inventory import recent_request
                title = 'Файлы на рабочем столе' if recent_request(q) else ' '.join(q.split())[:48]
                self.db.execute('UPDATE chats SET title=? WHERE id=?',(title,self.chat))
            self.db.execute("UPDATE chats SET updated=datetime('now','localtime') WHERE id=?",(self.chat,))
            self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,?)",(self.chat,q,source))
        self.kit.files.clear()
        self.input.clear()
        if not self.effects['reduce'] and self.history:
            fade(self.view)
        self.count = 60
        self.save_draft()
        self.reload(self.chat)
        self.start(args,started)
        self.job.trace.intervals.append(('history_sql',history_start-started,history_end-started))

    def start(self,args,started=None):
        self.model_picker.setEnabled(False)
        self.thinking_picker.setEnabled(False)
        self.notice.clear()
        self.project.setEnabled(False)
        self.vision_picker.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.activity('thinking')
        if args:
            self.cue('send')
        self.phase = 'Анализ запроса'
        self.usage.clear()
        self.access.setEnabled(False)
        self.engine.resources.begin('Запрос' if args else 'Загрузка')
        self.state.setStyleSheet('color:#c8b5ff')
        self.view.paint_trace=None
        self.view.after_paint=None
        self.job = Job(self.engine,args)
        if (not args and not self.paths() and not self.pending_enter
                and self.model_picker.currentData() in (self.engine.model,'Авто')):
            from .qwen35 import PROFILE
            if os.getenv('LUNA_SYNTHETIC')=='1':
                if not self.history:
                    self.job.prefix_mode=os.getenv('LUNA_PREFIX_LAB','')
            elif self.engine.model==PROFILE and not self.input.toPlainText().strip():
                self.job.prefix_mode='idle'
        if started is not None:
            self.job.trace.start = started
            self.job.trace.intervals.append(("ui",0,perf_counter()-started))
        import uuid
        self.generation+=1
        trace=self.job.trace
        trace.epoch=self.generation
        trace.chat_key=self.chat_keys.setdefault((self.folder,self.chat),uuid.uuid4().hex)
        trace.accepted=perf_counter()-trace.start
        trace.visual_id=self.engine.vision_model
        if args:
            trace.selected_id=args[3][3] or args[3][4]
            trace.selected='Авто' if trace.selected_id=='Авто' else public_name(trace.selected_id)
        self.job.permission.connect(self.authorize)
        self.previewing = False
        self.job.preview.connect(self.preview_chunk)
        self.job.piece.connect(self.chunk)
        self.job.usage.connect(self.set_usage)
        self.job.progress.connect(self.file_status)
        self.pulse.start()
        self.meter.setRange(0,0)
        self.notice.setStyleSheet('color:#f5a6b6')
        self.job.finished.connect(self.done)
        self.go.setEnabled(True)
        if args is not None:
            self.kit.send_icon(True)
            self.animate()
            for w in (self.project,self.list,self.new,self.add,self.tray,self.chip):
                w.setEnabled(False)
        self.job.enqueued=perf_counter()
        self.job.start()
        self.fit_hero()

    def preview_chunk(self,text):
        self.chunk(text,True)

    def chunk(self,text,preview=False):
        # Replace the provisional VL stream with the final, attributed desktop reply.
        if isinstance(self.sender(),Job) and self.sender()!=self.job:
            return
        if self.previewing and not preview:
            self.partial = ''
        self.previewing = preview
        if self.job and self.job.cancelled:
            return
        first = not self.partial
        if first:
            self.activity('generating')
        self.partial += text
        self.kit.loader.hide()
        if not self.draw_timer.isActive():
            self.draw_timer.start(0 if first else (40 if os.getenv('LUNA_OLD_DRAW') == '1' else 16))

    def done(self):
        if not self.job or self.sender() is not self.job:
            return
        job = self.job
        metrics = job.trace.finish('cancelled' if job.cancelled else 'error' if job.error else job.outcome)
        self.view.paint_trace=None
        release_start=perf_counter()
        self.engine.resources.finish()
        job.trace.intervals.append(('release',release_start-job.trace.start,perf_counter()-job.trace.start))
        self.sync_picker()
        self.model_picker.setEnabled(True)
        self.thinking_picker.setEnabled(True)
        job,self.job = self.job,None
        self.access.setEnabled(True)
        self.export_btn.setEnabled(not self.export_job)
        self.vision_picker.setEnabled(True)
        self.pulse.stop()
        self.draw_timer.stop()
        self.set_usage(getattr(self,'used',0))
        published = (job.args is not None and self.engine.receipt is not None and
                     self.engine.receipt.request_id==job.request_id)
        stopped = job.cancelled and not published
        if published and job.cancelled:
            self.partial = 'Сохранено и проверено · '+self.engine.receipt.path+'\nОстановка запрошена после записи.'
        if stopped:
            job.error = ''
        ready = not stopped and self.engine.process and self.engine.process.poll() is None
        idle = 'Ошибка загрузки' if job.error and not job.args else 'Модель остановлена'
        self.state.setText('●   '+FLASH if ready else ('○   Пауза' if stopped else '○   '+idle))
        if job.args and (job.error or stopped or job.source and not self.engine.evidence):
            # A completed generation can be an explanation or clarification.
            # Only the deterministic path may label an ok result as an action.
            success = 'Ответ получен' if metrics['calls'] else 'Выполнено'
            labels = dict(ok=success, waiting='Нужно уточнение', no_coordinates='Нет координат',
                          paused='Пауза', not_found='Не найдено', partial='Частично', cancelled='Остановлено', unknown='Нужна сверка', forbidden='Запрещено',
                          unavailable='Недоступно', error='Ошибка', sent='Передано')
            self.usage.setText(labels.get(metrics['outcome'],'Ответ получен'))
            self.usage.setToolTip(job.source)
            self.meter.setValue(0)
        self.state.setToolTip(model_label(self.engine.model) if ready else idle)
        if (job.error or stopped) and not self.intro and not self.effects['reduce']:
            fade(self.notice)
        self.state.setStyleSheet('color:#9bc9b7' if ready else 'color:#e396a1')
        self.notice.setText(job.error or ('Ответ остановлен.' if stopped else ''))
        self.activity('error' if job.error else 'complete' if job.args and not stopped else 'idle')
        if not self.closing:
            from .panel26 import demo_bar
            demo_bar(self)
            if not job.args and not job.error and not self.pending_enter:
                from .choices26 import recovery
                try:
                    self.notice.setText(recovery(self.engine,self.chat))
                except (ValueError,OSError):
                    self.notice.setText('Проверь журнал перед повтором.')
        if job.args is not None:
            if self.partial and not stopped and not job.error:
                self.cue('reply')
            if self.partial:
                text = self.partial + ('\n\n[Ответ прерван]' if stopped or job.error else '')
                source = 'Источник · '+job.source if job.source else ''
                if source and self.engine.evidence:
                    if not stopped and not job.error:
                        from .core import verify
                        text = complete_codes(text,job.args[1],self.engine.evidence)
                        text += verify(text,self.engine.evidence)
                with self.db:
                    key = self.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,?)",(self.chat,text,source)).lastrowid
                    self.db.execute('INSERT INTO response_metrics VALUES(?,?)',(key,json.dumps(metrics)))
                    item = self.engine.receipt
                    if item and not stopped and not job.error:
                        self.db.execute('INSERT INTO file_receipts VALUES(?,?,?,?)',
                                        (key,str(item.root),item.path,json.dumps(item.revision)))
                    if source and self.engine.evidence:
                        self.db.execute('INSERT INTO evidence VALUES(?,?)',(key,json.dumps(self.engine.evidence,ensure_ascii=False)))
                self.history.append(('assistant',text,source))
            elif job.error and not stopped:
                with self.db:
                    key = self.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,'')",(self.chat,job.error)).lastrowid
                    self.db.execute('INSERT INTO response_metrics VALUES(?,?)',(key,json.dumps(metrics)))
                self.history.append(('assistant',job.error,''))
            elif not stopped:
                self.notice.setText('Модель вернула пустой ответ.')
            self.partial = ''
            self.draw()
            if not self.effects['reduce'] and not stopped and not job.error and self.history and self.history[-1][0]=='assistant':
                fade(self.view)
            if job.error and not self.input.toPlainText():
                self.input.setPlainText(job.args[1])
            self.chip.setVisible(bool(self.paths() and self.engine.excerpts and not job.error))
            self.kit.adjust()
            if stopped or job.error:
                for path in self.paths():
                    if not self.states.get(path,'').startswith('Готово'):
                        self.states[path] = 'Остановлено' if stopped else 'Ошибка чтения'
                self.show_files()
        if job.args and not stopped and not job.error and self.history:
            # One-shot replies may finish before the streaming draw timer fires.
            self.view.paint_trace=job.trace
            self.view.after_paint=(lambda *_:None,None,None)
            self.view.viewport().update()
        if job.args and self.diagnostic_once:
            metrics=job.trace.finish(metrics['outcome'])
            self.diagnostic_once=False
            summary={k:metrics[k] for k in ('request_id','task_id','step_id','operation_id',
                     'run_id','epoch','chat','kind','accepted','total','first_draw','calls','outcome','model','first_paint','last_paint',
                     'queued','ttft','startup','prefill','generation','decode_tokens','rate',
                     'process_change','inference','intervals','first_http','cancel_at','tools','observations','frames') if k in metrics}
            summary['route']=job.trace.route or ('generation' if metrics['calls'] else 'adapter')
            summary['steps']=job.trace.operations
            from .config import VERSION,build_id
            summary.update(version=VERSION,build=build_id())
            self.save_diagnostic(summary)
            if not job.error and not stopped and self.history:
                self.view.paint_trace=job.trace
                self.view.after_paint=(self.painted,summary,self.folder)
                self.view.viewport().update()
        if job.args and not stopped and not job.error and self.engine.recent:
            self.kit.files.show(job.args[1],self.engine.recent)
        self.kit.send_icon(False)
        for w in (self.project,self.list,self.new,self.add,self.tray,self.chip,self.go):
            w.setEnabled(True)
        self.fit_hero()
        if not self.intro:
            self.input.setFocus()
        job.trace.ready=perf_counter()-job.trace.start
        pending, self.pending_enter = self.pending_enter, None
        job.deleteLater()
        if self.closing:
            self.close()
        elif pending:
            owner, scope, entered = pending
            if (owner==job.request_id and not job.error and not self.intro and scope == self.enter_scope()
                    and (job.args is None or stopped) and not published
                    and job.outcome not in ('unknown','sent','partial')
                    and not any(op.get('effect') and op.get('outcome')!='CONFIRMED_FAILURE'
                                for op in job.trace.operations)
                    and (job.args is None or (
                        getattr(self.engine,'outcome',None) not in ('unknown','sent','partial')
                        and not getattr(self.engine,'effect_requested',False)))):
                delay = perf_counter() - entered
                self.send(queued_at=entered)
                if self.job:
                    self.job.trace.intervals.append(('deferred_enter',0,delay))
            else:
                self.notice.setText(job.error or 'Проверь черновик и результат предыдущей операции перед отправкой.')

        elif self.command_queue:
            self.drain_commands(job)

    def painted(self,summary,folder,trace):
        if self.folder==folder and self.engine.request_id==summary['request_id']:
            summary.update(first_paint=trace.first_paint,last_paint=trace.last_paint,ready=trace.ready,
                           total=max(summary['total'],trace.last_paint))
            self.save_diagnostic(summary,True)

    def save_diagnostic(self,summary,refresh=False):
        from tempfile import NamedTemporaryFile
        try:
            with NamedTemporaryFile('w',dir=self.folder,delete=False) as report:
                json.dump(summary,report,ensure_ascii=False,indent=2)
            os.replace(report.name,self.folder/'diagnostic.json')
            if refresh:
                return
            self.notice.setText((self.notice.text()+' · ' if self.notice.text() else '')+
                                'Диагностика сохранена в diagnostic.json')
            self.notice.setToolTip(str(self.folder/'diagnostic.json'))
        except OSError:
            self.notice.setText('Не удалось сохранить диагностику.')

    def closeEvent(self,event):
        self.command_queue.clear()
        from .hotkey26 import stop
        stop(self)
        self.idle_check.stop()
        self.screen_timer.stop()
        self.kit.files.clear()
        self.engine.desktop.controller.stop.set()
        self.control_stop.hide()
        self.engine.screen.stop()
        if self.intro:
            self.intro.finish(True)
        self.sound.shutdown()
        if self.export_job and not self.job:
            self.closing = True
            self.hide()
            event.ignore()
            return
        if self.job:
            self.closing = True
            self.job.cancelled = True
            self.job.trace.cancel_at=perf_counter()-self.job.trace.start
            self.job.requestInterruption()
            self.pulse.stop()
            self.engine.interrupt()
            self.hide()
            event.ignore()
            return
        self.save_draft()
        self.draw_timer.stop()
        self.settings.setValue('chat/'+self.folder.name,self.chat)
        if self.folder==self.root:
            self.settings.setValue('chat',self.chat)
        self.settings.setValue('geometry',self.saveGeometry())
        self.engine.close()
        self.settings.sync()
        self.db.close()
        event.accept()

def main():
    os.umask(0o077)
    app = QApplication(sys.argv)
    app.setApplicationName('Luna-Compare-dev26' if os.getenv('LUNA_COMPARE')=='1' else 'Luna-Astra-dev26-trial')
    app.setDesktopFileName("Luna-Astra")
    app.setStyle('Fusion')
    app.setStyleSheet((ASSETS/'style.qss').read_text())
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    folder.mkdir(parents=True,exist_ok=True)
    logging.basicConfig(filename=folder/'luna.log',level=logging.WARNING)
    instance = Instance(folder)
    try:
        if not instance.acquire():
            return
    except RuntimeError as error:
        QMessageBox.warning(None,'Luna',str(error))
        return
    try:
        window = Window(folder)
        from .config import VERSION,build_id
        logging.warning("Luna %s build=%s platform=%s",VERSION,build_id(),app.platformName())
        instance.bind(window)
        window.launch()
        window.show()
        QTimer.singleShot(500,window.observe_on_start)
        result = app.exec()
    finally:
        instance.close()
    sys.exit(result)

if __name__=='__main__':
    main()
