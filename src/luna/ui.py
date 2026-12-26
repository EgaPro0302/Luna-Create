import json
from time import perf_counter
from .metrics import Trace, caption, current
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
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter) and not event.modifiers():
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
        self.trace = Trace()
        self.request_id = uuid.uuid4().hex
        self.engine,self.args = engine,args
        self.error = self.source = ''
        self.cancelled = False
    def ask(self, action, path, value):
        from threading import Event
        request = dict(action=action,path=path,value=value,done=Event(),allowed=False)
        self.permission.emit(request)
        while not request['done'].wait(.1):
            if self.isInterruptionRequested():
                raise InterruptedError
        return request['allowed']

    def run(self):
        token = current.set(self.trace)
        try:
            if self.args is None:
                self.engine.start(self.isInterruptionRequested)
            else:
                self.engine.preview = self.preview.emit
                self.engine.approve = self.ask
                self.source = self.engine.answer(*self.args,self.piece.emit,self.usage.emit,self.isInterruptionRequested,self.progress.emit,request_id=self.request_id)
        except InterruptedError:
            self.cancelled = True
        except Exception as exc:
            import httpx
            if isinstance(exc,httpx.HTTPError):
                self.engine.stop()
                self.error = 'Сбой локальной модели. Проверь журнал действий перед повтором.'
                return
            if self.cancelled:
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
        self.setWindowTitle(f'Luna {VERSION}')
        self.setWindowIcon(QIcon(ICON))
        self.resize(1180,780)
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
            self.settings.setValue('route/'+folder.name,'Авто')
        if model not in available_models():
            model = default
            self.settings.setValue('model',model)
        if self.comparing:
            self.setWindowTitle(f'Luna {VERSION} · Сравнение моделей')
            self.settings.setValue('model',model if model in available_models() else MODEL)
        self.engine = Engine(folder,limit if limit in CONTEXTS else DEFAULT_CONTEXT,
                             model if model in available_models() else MODEL,
                             self.settings.value('output',OUTPUT,type=int))
        self.draw_timer = QTimer(self,interval=90,singleShot=True)
        self.draw_timer.timeout.connect(self.draw)
        self.pulse = QTimer(self,interval=320)
        self.pulse.timeout.connect(self.animate)
        self.frame = 0
        self.job = self.chat = self.path = None
        self.closing = False
        self.partial = ''
        self.stream_key = None
        self.history = []
        root = QHBoxLayout(self)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)
        self.sidebar = side = QFrame(objectName='sidebar')
        side.setFixedWidth(248)
        root.addWidget(side)
        nav = QVBoxLayout(side)
        nav.setContentsMargins(14,15,14,12)
        nav.setSpacing(6)
        brand = row(nav)
        self.brand_logo = logo = Orbit(44)
        brand.addWidget(logo)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        brand.addLayout(titles,1)
        titles.addWidget(label('Luna','brand'))
        titles.addWidget(label('Локальный помощник'))
        self.project = button('',self.board,'project')
        self.project.setIcon(icon('project'))
        self.refresh_project()
        nav.addWidget(self.project)
        finder = button('  Поиск      Ctrl+K',self.find_all,'nav')
        finder.setIcon(icon('search'))
        finder.setShortcut('Ctrl+K')
        nav.addWidget(finder)
        self.new = button(' Новый диалог',self.create,'primary')
        self.new.setIcon(icon('new',True))
        self.new.setShortcut('Ctrl+N')
        nav.addWidget(self.new)
        nav.addSpacing(3)
        nav.addWidget(label('   ИСТОРИЯ','tag'))
        self.find = QLineEdit(placeholderText='Найти в диалогах…')
        self.find.setClearButtonEnabled(True)
        self.find.setToolTip('Введите текст и нажмите Enter для перехода к совпадению')
        self.find.returnPressed.connect(self.next_match)
        self.search_timer = QTimer(self,interval=180,singleShot=True)
        self.search_timer.timeout.connect(self.filter_chats)
        self.find.textChanged.connect(lambda: self.search_timer.start())
        nav.addWidget(self.find)
        self.list = QListWidget()
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.ElideRight)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self.menu)
        self.list.currentItemChanged.connect(self.select)
        nav.addWidget(self.list,1)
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
            self.engine.vision_model = NAME
        self.engine.tool_root = prefs.value('folder',self.desktop) or None
        self.engine.threads = (4 if prefs.value('autoThreads',True,type=bool)
                               else max(1,min(16,prefs.value('threads',6,type=int))))
        self.access = button('  Настройки',self.permissions,'nav')
        self.access.setIcon(icon('settings'))
        from .capture import ScreenCaptureManager
        manager = self.engine.screen = ScreenCaptureManager(self.engine.access)
        from .desktop import DesktopAgent
        self.engine.desktop = DesktopAgent(self.engine)
        from .resources import ResourceManager
        self.engine.resources = ResourceManager(self.engine)
        self.engine.resources.thread.start()
        controller = self.engine.desktop.controller
        self.control_stop = button('■ Остановить управление',controller.revoke)
        self.control_stop.setStyleSheet('background:#812638;color:white;padding:8px')
        nav.addWidget(self.control_stop)
        self.screen_status = button('',lambda: self.permissions(True),'nav')
        self.screen_status.setIcon(icon('screen'))
        nav.addWidget(self.screen_status)
        self.stop_screen = button('■  Остановить наблюдение',self.stop_observation)
        nav.addWidget(self.stop_screen)

        def update_screen():
            active = manager.state in ('Активно','Подключение','Ожидание разрешения')
            self.control_stop.setToolTip(controller.busy)
            if (controller.busy or active) and side.isHidden():
                side.show()
            self.control_stop.setVisible(bool(controller.busy))
            self.screen_status.setText('  '+(manager.source_name if manager.source else 'Экран')+' · '+manager.state)
            self.screen_status.setToolTip(manager.error or 'Управление захватом KDE')
            self.stop_screen.setVisible(active)

        self.screen_timer = QTimer(self,interval=150)
        self.screen_timer.timeout.connect(update_screen)
        self.screen_timer.start()
        update_screen()
        nav.addWidget(self.access)
        workspace = QFrame(objectName='workspace')
        main = QVBoxLayout(workspace)
        root.addWidget(workspace,1)
        self.workspace = main
        main.setContentsMargins(32,18,32,12)
        header = row(main)
        self.toggle = button('',self.toggle_sidebar,'quiet')
        self.toggle.setIcon(icon('sidebar'))
        self.toggle.setShortcut('Ctrl+B')
        self.toggle.setToolTip('Боковая панель · Ctrl+B')
        self.toggle.setAccessibleName('Боковая панель')
        header.addWidget(self.toggle)
        self.title = label('Новый диалог','heading')
        self.title.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        header.addWidget(self.title,1)
        self.state = label('◌   Загрузка модели')
        self.state.setMinimumWidth(170)
        self.state.setMaximumWidth(275)
        self.state.setWordWrap(True)
        header.addWidget(self.state)
        self.usage = label('0 %')
        self.usage.setMinimumWidth(144)
        self.usage.setToolTip('Доля контекста, занятая последним запросом')
        header.addWidget(self.usage)
        self.export_job = None
        self.export_btn = button('',self.export_chat,'quiet')
        self.export_btn.setIcon(icon('export'))
        self.export_btn.setAccessibleName('Экспорт')
        self.export_btn.setToolTip('Сохранить весь диалог в Markdown или PDF')
        header.addWidget(self.export_btn)
        self.meter = QProgressBar()
        self.meter.setFixedHeight(2)
        self.meter.setTextVisible(False)
        self.meter.setRange(0,0)
        main.addWidget(self.meter)
        self.stack = QStackedWidget()
        main.addWidget(self.stack,1)
        welcome = QWidget()
        hero = QVBoxLayout(welcome)
        hero.setSpacing(8)
        hero.addStretch()
        self.moon = moon = constellation()
        hero.addWidget(moon,0,Qt.AlignCenter)
        hero.addSpacing(-20)
        hero.addWidget(label('С чего начнём?','hero'),0,Qt.AlignCenter)
        hero.addWidget(label('Диалоги, документы и память хранятся на этом компьютере.'),0,Qt.AlignCenter)
        hero.addSpacing(12)
        quick = row(hero)
        quick.addStretch()
        for title,symbol,action in [('Документ','file',self.attach),('Проекты','project',self.board),
                                    ('Окна KDE','screen',self.window_prompt)]:
            shortcut = button(' '+title,action,'quick')
            shortcut.setIcon(icon(symbol))
            quick.addWidget(shortcut)
        quick.addStretch()
        hero.addStretch()
        self.stack.addWidget(welcome)
        self.count = 60
        self.older = button('Показать предыдущие сообщения',self.more)
        main.insertWidget(2,self.older)
        self.view = Transcript()
        self.view.setStyleSheet(f"font-size:{self.settings.value('size',12)}pt")
        self.view.setOpenLinks(False)
        self.view.anchorClicked.connect(self.link)
        self.view.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.stack.addWidget(self.view)
        self.stack.currentChanged.connect(lambda _:None if self.effects['reduce'] or self.intro else fade(self.stack))
        self.notice = label('')
        self.notice.setWordWrap(True)
        self.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.notice.setStyleSheet('color:#f5a6b6')
        main.addWidget(self.notice)
        panel = QFrame(objectName='composer')
        main.addWidget(panel)
        compose = QVBoxLayout(panel)
        compose.setContentsMargins(12,9,12,12)
        self.tray = QListWidget()
        self.tray.setObjectName('tray')
        self.tray.setSelectionMode(QAbstractItemView.NoSelection)
        self.tray.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tray.hide()
        compose.addWidget(self.tray)
        self.states = {}
        self.input = Input(objectName='input')
        self.input.setToolTip('Заметка: текст  ·  Задача: текст  ·  Запомни: факт  ·  Новая тема')
        self.input.setPlaceholderText('Напиши сообщение или перетащи файлы сюда…')
        self.setAcceptDrops(True)
        for target in (self.input,self.tray,self.view):
            target.setAcceptDrops(False)
        self.input.setFixedHeight(68)
        self.input.submit.connect(self.send)
        compose.addWidget(self.input)
        tools = row(compose)
        self.add = button('',self.attach,'quiet')
        self.add.setIcon(icon('attach'))
        self.add.setAccessibleName('Вложение')
        self.add.setToolTip('Прикрепить файлы')
        tools.addWidget(self.add)
        self.model_picker = QComboBox()
        self.model_picker.setAccessibleName('Модель чата')
        self.model_picker.setSizePolicy(QSizePolicy.Preferred,QSizePolicy.Fixed)
        self.model_picker.setMinimumWidth(120)
        self.model_picker.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.model_picker.setToolTip('Модель для текущего чата и новых запросов')
        self.sync_picker()
        self.model_picker.activated.connect(self.switch_model)
        tools.addWidget(self.model_picker)
        self.vision_picker = QComboBox()
        self.vision_picker.setMinimumWidth(112)
        self.vision_picker.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Fixed)
        self.vision_picker.setAccessibleName('Модель зрения')
        self.vision_picker.setToolTip('Модель для анализа изображения экрана')
        for code,name in self.vision_choices.items():
            self.vision_picker.addItem('Зрение · '+name.split(' · ')[-1],code)
            self.vision_picker.setItemData(self.vision_picker.count()-1,name,Qt.ToolTipRole)
        self.vision_picker.setCurrentIndex(self.vision_picker.findData(self.engine.vision_model))
        self.vision_picker.activated.connect(self.switch_vision)
        tools.addWidget(self.vision_picker,1)
        self.vision_picker.setMaximumWidth(195)
        self.chip = button('Фрагменты',self.excerpts)
        self.chip.hide()
        tools.addWidget(self.chip)
        tools.addStretch(1)
        self.go = button('Отправить  ↑',self.action,'primary')
        tools.addWidget(self.go)
        foot = row(main)
        foot.addWidget(label('Enter — отправить     ·     Shift + Enter — новая строка'))
        foot.addStretch()
        self.copy = button(' Ответ',self.copy_last,'quiet')
        self.copy.setIcon(icon('copy'))
        self.copy.setToolTip('Копировать последний ответ')
        foot.addWidget(self.copy)
        last = self.settings.value('chat/'+folder.name,self.settings.value('chat',0,type=int) if folder==self.root else 0,type=int)
        self.reload(last if self.db.execute('SELECT 1 FROM chats WHERE id=?',(last,)).fetchone() else None)
        self.input.setFocus()
        self.entrance=[(foot.itemAt(0).widget(),5.99),(self.copy,5.99),(self.export_btn,5.6),(side,5.31),(self.title,5.4),(self.state,5.44),(self.usage,5.48),
                       (self.meter,5.52),(hero.itemAt(3).widget(),5.79),(hero.itemAt(4).widget(),5.87),
                       (panel,5.87),(self.view,5.53)]
        self.start(None)

    def toggle_sidebar(self):
        if self.engine.desktop.controller.busy or self.engine.screen.state=='Активно':
            self.sidebar.show()
            return
        self.sidebar.setVisible(self.sidebar.isHidden())
        if not self.effects['reduce'] and self.sidebar.isVisible():
            fade(self.sidebar)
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
            indicator.setText('● '+manager.state+' · '+manager.source_name+'  '+manager.error)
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
        observe.setChecked(prefs.value('observeOnStart',True,type=bool))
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
        vision_choice.setCurrentIndex(max(0,vision_choice.findData(self.engine.vision_model)))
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
        for line in ('Переключение окон KWin и возврат по команде.',
                     'Alt+Tab, Alt+Shift+Tab и сдвиг указателя на 60 единиц.',
                     'Для ввода KDE отдельно запрашивает доступ RemoteDesktop.',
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
                observe.setChecked(prefs.value('observeOnStart',True,type=bool))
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
            connect = not prefs.value('observeOnStart',True,type=bool) or code!=access.preset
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
            self.engine.tool_root = root
            self.engine.threads = threads.value()
            if changed:
                self.engine.last_files.clear()
                self.engine.created_files.clear()
                self.engine.receipts.clear()
                self.engine.selections.clear()
            self.draw()
            if connect and observe.isChecked() and code!='deny' and not manager.source:
                manager.start(retry=True)
            dialog.accept()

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
        for widget in (self.brand_logo,self.moon):
            if isinstance(widget,Orbit):
                widget.state(mode,self.effects['reduce'])
            else:
                root=widget.rootObject()
                root.setProperty('reduced',self.effects['reduce'])
                root.setProperty('mode',mode)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        if hasattr(self,'moon'):
            self.fit_hero()

    def fit_hero(self):
        height = self.height() - (self.tray.height() if self.paths() else 0)
        self.moon.setVisible(height>=700)
        narrow = self.width()<1090 and not self.sidebar.isHidden()
        edge = 16 if narrow else max(32,(self.width()-1250)//2)
        self.workspace.setContentsMargins(edge,16,edge,10)
        if hasattr(self,'vision_picker'):
            for i,key in enumerate(self.vision_choices):
                text = public_name(key)
                if narrow:
                    text = 'Зрение · '+('Max' if text=='Luna Max' else 'База')
                else:
                    text = 'Зрение · '+text if text=='Luna Max' else text
                self.vision_picker.setItemText(i,text)
            self.vision_picker.setFixedWidth(140 if narrow else 181)
            self.usage.setVisible(not narrow)
            self.chip.setText('Текст' if narrow else 'Фрагменты')
            self.chip.setToolTip('Показать фрагменты документов')

    def dragEnterEvent(self,event):
        urls = event.mimeData().urls()
        if self.add.isEnabled() and urls and all(u.isLocalFile() for u in urls):
            event.acceptProposedAction()

    def dropEvent(self,event):
        urls = event.mimeData().urls()
        if not self.add.isEnabled() or not urls or not all(u.isLocalFile() for u in urls):
            return
        files = list(dict.fromkeys(self.paths()+[u.toLocalFile() for u in urls]))
        if len(files)>MAX_FILES or any(Path(p).suffix.lower() not in FORMATS or not Path(p).is_file() for p in files):
            self.notice.setText('Выберите до шести поддерживаемых документов. Форматы указаны в разделе «Файлы».')
            return
        self.set_files(files)
        self.notice.clear()
        event.acceptProposedAction()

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
        for key,title,date,pinned in self.db.execute(
                'SELECT id,title,updated,id IN (SELECT chat FROM pins) AS pinned FROM chats '
                'ORDER BY pinned DESC,updated DESC,id DESC'):
            item = QListWidgetItem(self.list.fontMetrics().elidedText(title,Qt.ElideRight,196))
            item.setData(Qt.UserRole,key)
            item.setData(Qt.UserRole+1,title)
            item.setToolTip(title+' · '+date)
            self.list.addItem(item)
            if pinned:
                item.setText('◆ '+item.text())
            item.setIcon(icon("file"))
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
            return
        with self.db:
            key = self.db.execute("INSERT INTO chats VALUES(NULL,'Новый диалог',datetime('now','localtime'))").lastrowid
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
        self.stream_key = None
        self.older.setVisible(len(self.history)>self.count)
        self.stack.setCurrentIndex(int(bool(self.history)))
        self.export_btn.setVisible(bool(self.history))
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
            file_text = source in ('Источник · Локальные файлы','Источник · Рабочий стол')
            if user or file_text:
                output.append('<p>'+html.escape(text).replace('\n','<br>')+'</p>')
            else:
                doc = QTextDocument()
                doc.setDefaultFont(self.view.font())
                doc.setMarkdown(text,QTextDocument.MarkdownNoHTML)
                output.append(doc.toHtml().split('<body',1)[1].split('>',1)[1].split('</body>')[0])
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
                output.append('<p style="color:#B6AFC4;font-size:13px">'+html.escape(source).replace('\n','<br>')+'</p>')
            metric = ''
            if not user and stats.get(mid):
                data = json.loads(stats[mid])
                metric = caption(data)
                if data.get("models"):
                    metric += " · "+", ".join(s["base"]+" "+s["quantization"] for s in data["models"])
                output.append('<p style="color:#aaa8bd;font-size:12px">'+html.escape(metric)+'</p>')
            longest = max((self.view.fontMetrics().horizontalAdvance(line[:180]) for line in text.splitlines()),default=0)
            ideal = 10000 if source or not user and ('|' in text or '```' in text) else max(255 if user else 160,longest+75)
            if metric:
                ideal = max(ideal,self.view.fontMetrics().horizontalAdvance(metric)+50)
            messages.append((not user,''.join(output),ideal))
        bar = self.view.verticalScrollBar()
        follow = bar.maximum()-bar.value()<30 or not self.partial
        position = bar.value()
        if self.partial:
            messages.append((True,'<b style="color:#c9bedf">Luna</b><!--stream-->',10000))
        self.stream_cursor = self.view.render(messages,self.partial,cards)
        if self.partial:
            self.stream_key = (self.chat,len(self.history),self.count,self.view.font().pointSize())
            self.rendered = self.partial
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum() if follow else position)

    def link(self,url):
        if url.scheme() in ('https','http'):
            QDesktopServices.openUrl(url)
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
        job,self.export_job = self.export_job,None
        self.export_btn.setEnabled(not self.job)
        self.notice.setStyleSheet('color:#f5a6b6' if job.error else 'color:#9bc9b7')
        self.notice.setText(job.error or 'Диалог сохранён · '+Path(job.args[0]).name)
        job.deleteLater()
        if self.closing:
            self.close()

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
            self.set_files(dialog.selected)
            self.input.setFocus()
        dialog.deleteLater()

    def set_files(self,paths):
        if set(map(str,paths))-set(self.paths()):
            self.cue('file')
            if not self.effects['reduce']:
                fade(self.tray)
        self.path = list(dict.fromkeys(map(str,paths)))
        self.states = {}
        with self.db:
            self.db.execute('DELETE FROM attachments WHERE chat=?',(self.chat,))
            self.db.executemany("INSERT OR IGNORE INTO catalog(path,collection,category) VALUES(?,'','')",[(p,) for p in self.path])
            self.db.executemany('INSERT INTO attachments VALUES(?,?)',[(self.chat,p) for p in self.path])
        self.chip.hide()
        self.show_files()

    def file_status(self,path,state):
        if isinstance(self.sender(),Job) and self.sender()!=self.job:
            return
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
        if (prefs.value('observeOnStart',True,type=bool) and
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
        self.model_picker.addItem('По задаче · '+names.get(self.engine.model,'Локально'),'Авто')
        for name in names:
            self.model_picker.addItem(names[name],name)
            self.model_picker.setItemData(self.model_picker.count()-1,
                names[name],Qt.ToolTipRole)
        route = self.settings.value('route/'+self.folder.name,'')
        index = self.model_picker.findData(route or self.settings.value('model',self.engine.model))
        if index<0:
            self.settings.setValue('route/'+self.folder.name,'Авто')
            index = 0
        self.model_picker.setCurrentIndex(index)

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
            self.settings.setValue('route/'+self.folder.name,dialog.route.currentData())
            self.settings.setValue('memory',dialog.memory.isChecked())
            self.settings.setValue('notes',dialog.notes.isChecked())
            self.settings.sync()
            self.sync_picker()
            chosen = self.model_picker.currentData()
            if chosen!='Авто' and chosen!=self.engine.model:
                self.engine.interrupt()
                self.engine.model=chosen
                self.start(None)
            self.view.setStyleSheet(f'font-size:{size}pt')
            self.draw()
        dialog.deleteLater()

    def animate(self):
        if not self.job or self.job.cancelled:
            return
        mins,secs = divmod(int(perf_counter()-self.job.trace.start),60)
        text = self.phase if self.job.args else 'Загрузка модели'
        self.state.setText(f'{mins:02}:{secs:02}  ·  '+text)

    def set_usage(self,n):
        if self.job and self.job.args:
            self.usage.setToolTip(self.engine.intent+' · '+public_name(self.engine.model))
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
            self.engine.cancel_request()
            self.go.setEnabled(False)
            self.state.setText('Останавливаю…')
        else:
            self.send()

    def send(self):
        started = perf_counter()
        q = self.input.toPlainText().strip()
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
        command = COMMAND.match(q)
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
        args = (history_for(self.db,self.chat),q,self.paths(),scope)
        from .core import analyze
        active = analyze(q,self.paths(),args[0],scope[2])
        source = ', '.join(Path(p).name for p in active.paths)
        with self.db:
            if not self.history and self.list.currentItem().data(Qt.UserRole+1)=='Новый диалог':
                self.db.execute('UPDATE chats SET title=? WHERE id=?',(' '.join(q.split())[:48],self.chat))
            self.db.execute("UPDATE chats SET updated=datetime('now','localtime') WHERE id=?",(self.chat,))
            self.db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,?)",(self.chat,q,source))
        self.input.clear()
        if not self.effects['reduce'] and self.history:
            fade(self.view)
        self.count = 60
        self.save_draft()
        self.reload(self.chat)
        self.start(args,started)

    def start(self,args,started=None):
        self.model_picker.setEnabled(False)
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
        self.job = Job(self.engine,args)
        if started is not None:
            self.job.trace.start = started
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
        self.go.setEnabled(args is not None)
        if args is not None:
            self.go.setText('Остановить')
            self.animate()
            for w in (self.project,self.list,self.new,self.add,self.tray,self.chip):
                w.setEnabled(False)
        self.job.start()

    def preview_chunk(self,text):
        self.chunk(text,True)

    def chunk(self,text,preview=False):
        # Replace the provisional VL stream with the final, attributed desktop reply.
        if isinstance(self.sender(),Job) and self.sender()!=self.job:
            return
        if self.previewing and not preview:
            self.partial = ''
        self.previewing = preview
        if not self.partial:
            self.activity('generating')
        self.partial += text
        if not self.draw_timer.isActive():
            self.draw_timer.start()

    def done(self):
        job = self.job
        metrics = job.trace.finish('cancelled' if job.cancelled else 'error' if job.error else 'ok')
        self.engine.resources.finish()
        self.sync_picker()
        self.model_picker.setEnabled(True)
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
        if job.source and not self.engine.evidence and not stopped:
            self.usage.setText('Выполнено')
            self.usage.setToolTip(job.source)
            self.meter.setValue(0)
        self.state.setToolTip(model_label(self.engine.model) if ready else idle)
        if (job.error or stopped) and not self.intro and not self.effects['reduce']:
            fade(self.notice)
        self.state.setStyleSheet('color:#9bc9b7' if ready else 'color:#e396a1')
        self.notice.setText(job.error or ('Ответ остановлен.' if stopped else ''))
        self.activity('error' if job.error else 'complete' if job.args and not stopped else 'idle')
        if job.args is not None:
            if self.partial and not stopped and not job.error:
                self.cue('done')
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
            if stopped or job.error:
                for path in self.paths():
                    if not self.states.get(path,'').startswith('Готово'):
                        self.states[path] = 'Остановлено' if stopped else 'Ошибка чтения'
                self.show_files()
        self.go.setText('Отправить  ↑')
        for w in (self.project,self.list,self.new,self.add,self.tray,self.chip,self.go):
            w.setEnabled(True)
        if not self.intro:
            self.input.setFocus()
        job.deleteLater()
        if self.closing:
            self.close()

    def closeEvent(self,event):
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
    app.setApplicationName('Luna-Compare' if os.getenv('LUNA_COMPARE')=='1' else 'Luna')
    app.setDesktopFileName("luna-local")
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
