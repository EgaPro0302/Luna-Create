"""Native widgets for the supplied 1600 × 900 design. All positions are logical pixels."""
from functools import lru_cache
from math import sin,cos
from time import monotonic
from PySide6.QtCore import Qt,QRect,QTimer,QSize,QEvent,QObject,QPointF,QRectF
from PySide6.QtGui import QRegion,QFont,QIcon,QPixmap,QFontDatabase,QPainter,QColor,QPen,QRadialGradient,QShortcut,QPalette
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QFrame,QLabel,QPushButton,QHBoxLayout,QVBoxLayout,QListWidget,
    QComboBox,QWidget,QLineEdit,QProgressBar,QAbstractItemView,QMenu,QApplication,
    QStyledItemDelegate,QStyle,QGraphicsOpacityEffect)
from .router import ASSETS
from .visuals import Starfield
from .startup import ease

KIT = ASSETS/'kit'


@lru_cache(maxsize=1)
def fonts():
    for path in (KIT/'fonts').glob('*.ttf'):
        QFontDatabase.addApplicationFont(str(path))


@lru_cache(maxsize=150)
def pix(name,size,color='#aaaab6',ratio=2):
    path = KIT/'Luna.svg' if name=='logo' else KIT/'icons'/(name+'.svg')
    svg = QSvgRenderer(path.read_bytes().replace(b'currentColor',color.encode()))
    img = QPixmap(size*ratio,size*ratio)
    img.fill(Qt.transparent)
    with QPainter(img) as p:
        svg.render(p)
    img.setDevicePixelRatio(ratio)
    return img


def glyph(widget,name,size=20,color='#aaaab6'):
    widget.setIcon(QIcon(pix(name,size,color)))
    widget.setIconSize(QSize(size,size))


def text(parent,value,size=15,color='#f2f2f5',bold=False):
    label = QLabel(value,parent)
    label.setTextFormat(Qt.PlainText)
    font = '700 '+str(size)+'px Manrope' if bold else str(size)+'px Inter'
    label.setStyleSheet(f'background:transparent;border:0;color:{color};font:{font};padding:0')
    return label


def button(parent,title,slot,image='',name='flat',size=20,color='#aaaab6'):
    b = QPushButton(title,parent,objectName=name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    if image:
        glyph(b,image,size,color)
    b.setAccessibleName(title.strip() or image)
    return b


@lru_cache(maxsize=5)
def layer(name):
    return QPixmap(str(KIT/(name+'.png')))


RINGS = [(322,57,2.19,.115,4,'a69ac067',.68),(261,48,.47,.21,6,'d2c3ff8f',.92),
         (190,38,4.52,.27,3,'c4b5fb69',.68),(403,68,3.54,.11,2.5,'988abe54',.68)]


def sky(p,t,opening=False,static=False):
    from math import degrees,pi
    p.setRenderHints(QPainter.SmoothPixmapTransform|QPainter.Antialiasing)
    def draw(name,x=-595,y=-261):
        img = layer(name)
        p.drawPixmap(QRectF(x,y,img.width()/2,img.height()/2),img,QRectF(img.rect()))
    if static:
        draw('sky')
        return
    draw('glow' if opening else 'bg')
    for front in (False,True):
        if front:
            draw('moon',-115,-143)
            if not opening:
                draw('fg')
        p.save()
        p.rotate(degrees(-.162))
        for j,(a,b,phase,speed,r,rgba,width) in enumerate(RINGS):
            k = ease(.13+.07*j,1.14+.09*j,t) if opening else 1
            angle = phase+speed*t-2.6*(1-k)
            if opening:
                p.save()
                p.setClipRect(QRectF(-500,0 if front else -180,1000,180))
                pen = QPen(QColor(*bytes.fromhex(rgba)),width)
                if j==3:
                    pen.setDashPattern([1.5/width,5/width])
                p.setPen(pen)
                p.drawArc(QRectF(-a,-b,2*a,2*b),round(-degrees(angle-2*pi*k)*16),round(-5760*k))
                p.restore()
                r *= ease(.12,.43,t)
            if (sin(angle)>0)!=front or not r:
                continue
            center = QPointF(a*cos(angle),b*sin(angle))
            radius = r*(3.7+3*(1-k))
            glow = QRadialGradient(center,radius)
            glow.setColorAt(0,QColor(199,174,255,128))
            glow.setColorAt(1,QColor(199,174,255,0))
            p.setPen(Qt.NoPen)
            p.setBrush(glow)
            p.drawEllipse(center,radius,radius)
            p.setBrush(QColor('#efeaff'))
            p.drawEllipse(center,r,r)
        p.restore()


class Planet(Starfield):
    def __init__(self,parent):
        super().__init__()
        self.setParent(parent)
        self.setMinimumSize(0,0)
        self.setMaximumSize(16777215,16777215)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.scale = 1
        self.origin = monotonic()
        self.clock.setInterval(33)

    def tick(self):
        if self.window().isMinimized() or self.reduced or self.window().intro:
            return
        old,self.seconds = self.seconds,monotonic()-self.origin
        # The three PNG layers are fixed. Invalidate just the old and new halos.
        dirty = QRegion()
        for a,b,phase,speed,r,*_ in RINGS:
            for t in (old,self.seconds):
                u = phase+speed*t
                x,y = a*cos(u),b*sin(u)
                cx = self.width()/2+self.scale*(x*cos(.162)+y*sin(.162))
                cy = self.scale*(261+y*cos(.162)-x*sin(.162))
                d = round(r*3.7*self.scale)+3
                dirty |= QRect(round(cx)-d,round(cy)-d,2*d,2*d)
        self.update(dirty)

    def paintEvent(self,event):
        with QPainter(self) as p:
            p.translate(self.width()/2,261*self.scale)
            p.scale(self.scale,self.scale)
            sky(p,self.seconds,static=self.reduced)


class History(QStyledItemDelegate):
    def sizeHint(self,option,index):
        return QSize(180,43+(54 if index.data(Qt.UserRole+2) else 0))

    def paint(self,p,option,index):
        p.save()
        p.translate(option.rect.topLeft())
        p.setRenderHint(QPainter.Antialiasing)
        font = self.parent().font()
        if title:=index.data(Qt.UserRole+2):
            font.setPixelSize(13)
            p.setFont(font)
            p.setPen(QColor('#868994'))
            p.drawText(13,35,title)
            p.translate(0,54)
        width = option.rect.width()
        selected = option.state & QStyle.State_Selected
        if selected or option.state & QStyle.State_MouseOver:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#262431' if selected else '#22242b'))
            p.drawRoundedRect(QRectF(0,0,width,41),10,10)
        font.setPixelSize(15)
        font.setLetterSpacing(QFont.AbsoluteSpacing,-.24)
        p.setFont(font)
        p.setPen(QColor('#ded6ff' if selected else '#c5c6cf'))
        p.drawText(13,26,p.fontMetrics().elidedText(index.data(),Qt.ElideRight,width-26))
        p.restore()


class Shell(QObject):
    def __init__(self,w,Input,Transcript):
        super().__init__(w)
        self.w = w
        self.previous_layout = None
        fonts()
        w.setObjectName('lunaKit')
        w.setStyleSheet((KIT/'shell.qss').read_text())
        self.collapsed = False
        self.connected = None
        self.stopping = None
        self.tried = False
        self.preview = 0.
        self.chat = 0.
        self.results = 1.
        self.pressed = 0.
        self.motion = QTimer(self,interval=16,timerType=Qt.PreciseTimer)
        self.motion.timeout.connect(self.step)
        self.transitions = {}
        root = QHBoxLayout(w)
        root.setContentsMargins(0,0,0,0)
        root.setSpacing(0)
        side = w.sidebar = QFrame(w,objectName='rail')
        root.addWidget(side)
        self.body = body = QFrame(w,objectName='body')
        root.addWidget(body,1)
        self.logo = QLabel(side)
        self.logo.setPixmap(pix('logo',42))
        self.brand = text(side,'Luna',29,bold=True)
        self.brand.setStyleSheet(self.brand.styleSheet()+';letter-spacing:-1.35px')
        w.toggle = button(side,'',w.toggle_sidebar,'panel')
        w.toggle.setToolTip('Боковая панель · Ctrl+B')
        QShortcut('Ctrl+B',w,activated=w.toggle_sidebar)
        self.reopen = button(body,'',w.toggle_sidebar,'panel')
        w.new = button(side,'  Новый диалог',w.create,'pen','newChat',20,'#c3b4ff')
        self.search = button(side,'  Поиск',w.find_all,'search','railItem')
        for b,letter in ((w.new,'N'),(self.search,'K')):
            QShortcut('Ctrl+'+letter,w,activated=b.click)
            text(b,'Ctrl '+letter,13,'#90929e').setGeometry(205,0,46,45)
        self.group = text(side,'Рабочее пространство',13,'#868994')
        self.nav = [button(side,'  '+title,fn,image,'railItem') for title,fn,image in
                    [('Проекты',w.board,'folder'),('Документы',w.browse,'files'),('Память',w.memory,'layers')]]
        self.today = text(side,'Сегодня',13,'#868994')
        w.find = QLineEdit(side,placeholderText='Найти в диалогах…')
        w.find.hide()
        w.find.setClearButtonEnabled(True)
        w.find.returnPressed.connect(w.next_match)
        w.search_timer = QTimer(w,interval=180,singleShot=True)
        w.search_timer.timeout.connect(w.filter_chats)
        w.find.textChanged.connect(lambda:w.search_timer.start())
        QShortcut('Ctrl+F',w,activated=self.search_history)
        w.list = QListWidget(side,objectName='history')
        w.list.setItemDelegate(History(w.list))
        w.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w.list.setTextElideMode(Qt.ElideRight)
        w.list.setContextMenuPolicy(Qt.CustomContextMenu)
        w.list.customContextMenuRequested.connect(w.menu)
        w.list.currentItemChanged.connect(w.select)
        w.access = button(side,'  Настройки',w.permissions,'gear','railItem')
        w.control_stop = button(side,'Остановить управление',w.engine.desktop.controller.revoke)
        w.control_stop.setStyleSheet('background:#812638;color:white')
        self.card = card = QFrame(side,objectName='monitor')
        w.screen_status = button(card,'  Экран',lambda:w.permissions(True),'monitor','monitorName',20,'#e2e2ed')
        self.dot = QLabel(card)
        self.status = text(card,'',13,'#989ba7')
        w.stop_screen = button(card,'',self.toggle_screen,'play','share',16)
        w.screen_timer = QTimer(w,interval=150)
        w.screen_timer.timeout.connect(self.update_screen)
        w.screen_timer.start()
        self.header = header = QFrame(body,objectName='top')
        w.project = button(header,'  Личное',w.board,'folder','crumb')
        w.refresh_project()
        self.divider = text(header,'/',15,'#565863')
        w.title = text(header,'Новый диалог',15,'#e9e9ef')
        self.local = button(header,' Локально',w.model,'cpu','local',18)
        self.sep = QFrame(header)
        self.sep.setStyleSheet('background:#32333a')
        w.export_job = None
        w.export_btn = button(header,'',w.export_chat,'share')
        w.export_btn.setToolTip('Экспорт Markdown или PDF')
        self.more = button(header,'',self.actions,'dots')
        w.state,w.usage,w.meter = QLabel(w),QLabel(w),QProgressBar(w)
        for widget in (w.state,w.usage,w.meter):
            widget.hide()
        self.home = QWidget(body,objectName='home')
        w.moon = Planet(self.home)
        self.hello = text(self.home,'С чего начнём?',48,bold=True)
        self.hello.setStyleSheet(self.hello.styleSheet()+';letter-spacing:-1.95px')
        self.sub = text(self.home,'Могу найти файл, разобрать документ или посмотреть на экран.',17,'#a4a5b1')
        self.quick = QWidget(self.home,objectName='quickBar')
        row = QHBoxLayout(self.quick)
        row.setContentsMargins(0,0,0,0)
        row.setSpacing(32)
        row.addStretch()
        for title,fn,image in [('Разобрать документ',w.attach,'file'),('Посмотреть на экран',self.look,'monitor'),
                               ('Открыть проект',w.board,'folder')]:
            row.addWidget(button(self.quick,'  '+title,fn,image,'quickKit',20,'#ada3ce'))
        row.addStretch()
        w.count = 60
        w.older = button(body,'Показать предыдущие сообщения',w.more)
        w.view = Transcript()
        w.view.setParent(body)
        w.view.setStyleSheet(f"font:{w.settings.value('size',14)}pt Inter;background:transparent;border:0;padding:0")
        w.view.setOpenLinks(False)
        w.view.anchorClicked.connect(w.link)
        w.notice = text(body,'',14,'#f59b9b')
        w.notice.setWordWrap(True)
        w.notice.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.panel = panel = QFrame(body,objectName='box')
        w.tray = QListWidget(panel,objectName='tray')
        w.tray.setSelectionMode(QAbstractItemView.NoSelection)
        w.tray.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        w.tray.hide()
        w.states = {}
        w.input = Input(panel,objectName='entry')
        w.input.setPlaceholderText('Напишите сообщение или прикрепите файл…')
        pal = w.input.palette()
        pal.setColor(QPalette.PlaceholderText,QColor('#9496a3'))
        w.input.setPalette(pal)
        w.input.document().setDocumentMargin(0)
        w.input.submit.connect(w.send)
        w.input.viewport().installEventFilter(self)
        w.input.installEventFilter(self)
        w.input.textChanged.connect(self.adjust)
        w.setAcceptDrops(True)
        for target in (w.input,w.tray,w.view):
            target.setAcceptDrops(False)
        w.add = button(panel,'',w.attach,'plus','plus',21,'#e3e3ed')
        w.add.setToolTip('Прикрепить файлы')
        w.model_picker = QComboBox(panel,objectName='modelKit')
        w.model_picker.setAccessibleName('Модель чата')
        w.sync_picker()
        w.model_picker.activated.connect(w.switch_model)
        w.model_picker.currentIndexChanged.connect(self.adjust)
        self.chevron = QLabel(panel)
        self.chevron.setPixmap(pix('down',15))
        self.chevron.setAttribute(Qt.WA_TransparentForMouseEvents)
        from .thinking import LABELS,FAST,AUTO,DEEP
        w.thinking_picker = QComboBox(panel,objectName='thinkingKit')
        w.thinking_picker.setAccessibleName('Режим мышления')
        tips={
            FAST:'Обычный ответ без дополнительного рассуждения.',
            AUTO:'Для сложных вопросов Luna сама включает дополнительную проверку.',
            DEEP:'Больше времени на код, математику, логику и анализ документов.',
        }
        for key,label in LABELS.items():
            w.thinking_picker.addItem(label,key)
            w.thinking_picker.setItemData(w.thinking_picker.count()-1,tips[key],Qt.ToolTipRole)
        w.thinking_picker.setCurrentIndex(w.thinking_picker.findData(w.engine.thinking))
        w.thinking_picker.setToolTip('Режим мышления\n'+'\n'.join(
            LABELS[k]+' — '+v[0].lower()+v[1:] for k,v in tips.items())+
            '\nВ Max доступно встроенное рассуждение. В Lite и Medium используются подсказки для проверки. '
            'Команды и точные вычисления выполняются сразу.')
        w.thinking_picker.activated.connect(w.switch_thinking)
        w.thinking_picker.currentIndexChanged.connect(self.adjust)
        self.thinking_chevron = QLabel(panel)
        self.thinking_chevron.setPixmap(pix('down',15))
        self.thinking_chevron.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.mode_divider = QFrame(panel)
        self.mode_divider.setStyleSheet('background:#444550;border:0')
        w.vision_picker = QComboBox(w)
        w.vision_picker.hide()
        for code,name in w.vision_choices.items():
            w.vision_picker.addItem(name,code)
        w.vision_picker.setCurrentIndex(w.vision_picker.findData(w.engine.vision_model))
        w.vision_picker.activated.connect(w.switch_vision)
        w.chip = button(panel,'Фрагменты',w.excerpts)
        w.chip.hide()
        self.mic = button(panel,'',self.voice,'mic')
        self.mic.setToolTip('Голосовой ввод недоступен. Локальный распознаватель речи не подключён.')
        w.go = button(panel,'',w.action,'arrow','sendKit',24,'#171427')
        self.safe = button(body,'  Данные остаются на этом устройстве',w.permissions,'lock','safe',14)
        w.copy = button(body,'',w.copy_last,'copy')
        w.copy.setToolTip('Копировать последний ответ')
        self.header.raise_()
        self.reopen.raise_()
        from .file_panel import Results
        self.files = Results(self)
        from .requests_nav import Requests
        self.requests = Requests(w,body)
        for key in (w.toggle,self.reopen,self.search,*self.nav,w.access,w.screen_status,
                    w.project,self.local,w.export_btn,self.more,w.older,w.add,w.chip,
                    self.mic,self.safe,w.copy,*self.quick.findChildren(QPushButton)):
            key.pressed.connect(lambda:w.cue('focus'))
        w.list.itemClicked.connect(lambda _:w.cue('focus'))
        self.fades = {}
        for widget in (self.files.thread,self.home):
            opacity = QGraphicsOpacityEffect(widget)
            opacity.setOpacity(1.)
            widget.setGraphicsEffect(opacity)
            self.fades[widget] = opacity
        self.loader = text(body,'',15,'#bca9ff')
        self.update_screen()

    def voice(self):
        self.w.notice.setText(self.mic.toolTip())
        self.adjust()

    def actions(self):
        w = self.w
        menu = QMenu(w)
        for title,fn in [('Сведения об ответе',self.details),('Поиск в истории',self.search_history),
                         ('Файлы',w.attach),('Настройки',w.permissions)]:
            menu.addAction(title,fn)
        menu.exec(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def details(self):
        from PySide6.QtWidgets import QMessageBox
        import json
        w = self.w
        data = w.db.execute('SELECT data FROM response_metrics JOIN messages ON message=id WHERE chat=? ORDER BY id DESC LIMIT 1',(w.chat,)).fetchone()
        body = w.state.text()+'\n'+w.usage.text()
        if data:
            from .metrics import caption
            stats = json.loads(data[0])
            body += '\n'+caption(stats)
            from .thinking import details
            if info:=details(stats):
                body += '\n'+info
            for model in stats.get('models',()):
                body += '\n'+model['role']+' · '+model.get('profile','Luna')
        QMessageBox.information(w,'Сведения об ответе',body)

    def look(self):
        w = self.w
        if not w.input.toPlainText().strip():
            w.input.setPlainText('Что изображено на экране?')
            w.send()
        else:
            self.toggle_screen(connect=True)

    def eventFilter(self,obj,event):
        w = self.w
        if event.type()==QEvent.MouseButtonPress and obj==w.input.viewport():
            w.cue('focus')
            self.panel.setStyleSheet('QFrame#box{border-color:#9685ce}')
        elif event.type()==QEvent.FocusOut and obj==w.input:
            self.panel.setStyleSheet('')
        return False

    def search_history(self):
        if self.w.sidebar.isHidden() or self.w.sidebar.width()==72:
            self.expanded = True
            self.w.sidebar.show()
        self.w.find.setVisible(self.w.find.isHidden())
        self.adjust()
        if self.w.find.isVisible():
            self.w.find.setFocus()
        else:
            self.w.find.clear()

    def toggle_screen(self,checked=False,connect=False):
        w = self.w
        m = w.engine.screen
        if self.stopping:
            return
        if m.state in ('Активно','Подключение','Ожидание разрешения','Получен кадр'):
            if connect:
                return
            w.cue('stop-press')
            self.stopping = m.worker
            w.stop_observation()
        else:
            w.cue('share-press')
            self.tried = True
            try:
                m.start(retry=True)
            except ValueError as exc:
                w.notice.setText(str(exc))
        self.update_screen()

    def update_screen(self):
        w = self.w
        m = w.engine.screen
        busy = w.engine.desktop.controller.busy
        w.control_stop.setVisible(bool(busy))
        w.control_stop.setToolTip(busy)
        if self.stopping and not self.stopping.is_alive():
            if m.worker is self.stopping and m.state=='Остановлено' and self.connected is m.stop_event:
                w.cue('share-ended')
            self.stopping = None
        with m.condition:
            frame = m.frames[-1][1] if m.frames else None
            state,session,source = m.state,m.stop_event,m.source_name
        title,action,symbol,color = 'Экран не подключён','Подключить экран' if self.tried else 'Транслировать экран','play','#878995'
        if self.stopping:
            title,action,symbol = 'Останавливаем…','Останавливаем…','pause'
        elif state=='Активно' and frame is not None and hasattr(frame,'fresh'):
            if frame.fresh:
                title,color = source+' · Подключён','#7ddab2'
                if self.connected is not session:
                    self.connected = session
                    self.tried = True
                    w.cue('share-ready')
            else:
                title,color = f'Кадру {int(monotonic()-frame.sampled)} с','#f59b9b'
            action,symbol = 'Остановить наблюдение','pause'
        elif state=='Ошибка':
            title,color,action = 'Нет доступа к экрану','#f59b9b','Подключить экран'
        elif state in ('Подключение','Ожидание разрешения','Получен кадр','Активно'):
            title,action,symbol,color = 'Подключение…','Отменить','x','#c4b5fc'
        if (busy or state in ('Активно','Подключение','Ожидание разрешения')) and w.sidebar.isHidden():
            w.sidebar.show()
        if self.status.text()!=title:
            self.status.setText(title)
            self.dot.setStyleSheet(f'background:{color};border-radius:3px')
            self.status.setStyleSheet('background:transparent;border:0;font:13px Inter;color:'+('#f59b9b' if color=='#f59b9b' else '#989ba7'))
        w.screen_status.setToolTip(m.error or title)
        self.status.setToolTip(m.error or title)
        if w.stop_screen.toolTip()!=action:
            w.stop_screen.setToolTip(action)
            glyph(w.stop_screen,symbol,16,'#dadbe5')
            w.stop_screen.setAccessibleName(action)
            self.adjust()
        w.stop_screen.setEnabled(not self.stopping)
        from .config import model_label
        self.local.setToolTip(w.state.text()+' · '+w.usage.text()+'\n'+model_label(w.engine.model)
                              +'\n'+model_label(w.engine.vision_model)+' · '+title)
        key = (busy,w.notice.text(),w.sidebar.isHidden(),w.isMinimized(),w.effects['reduce'])
        if hasattr(w,'kit') and self.previous_layout!=key:
            self.previous_layout = key
            self.adjust()
            if not w.moon.isVisible() or w.isMinimized() or w.effects['reduce']:
                w.moon.clock.stop()
            elif not w.moon.clock.isActive():
                w.moon.clock.start()

    def transition(self,key,target,duration):
        current = getattr(self,key)
        if self.w.effects['reduce'] or not self.w.isVisible():
            self.transitions.pop(key,None)
            setattr(self,key,target)
        elif self.transitions.get(key,(None,None))[1]!=target and (target!=current or key in self.transitions):
            self.transitions[key] = (current,target,monotonic(),duration)
            self.motion.start()
        self.adjust()

    def step(self):
        for key,(start,end,origin,duration) in list(self.transitions.items()):
            p = ease(0,duration,monotonic()-origin)
            setattr(self,key,start+(end-start)*p)
            if p>=1:
                del self.transitions[key]
        if not self.transitions:
            self.motion.stop()
        self.adjust()

    def adjust(self,*_):
        w = self.w
        if not hasattr(w,'kit') or not hasattr(w,'go'):
            return
        H = w.height()
        narrow = w.width()<1360 and not getattr(self,'expanded',False)
        sw = 72 if narrow else 292
        w.sidebar.setFixedWidth(sw)
        W = w.width()-(0 if w.sidebar.isHidden() else sw)
        def pos(widget,x,y,width,height):
            widget.setGeometry(round(x),round(y),max(0,round(width)),max(0,round(height)))
        short = H<800
        for item in (self.group,self.today,self.brand,self.logo,w.list,self.status,self.dot):
            item.setVisible(not narrow)
        pos(self.logo,23,23,42,42)
        pos(self.brand,77,17,152,54)
        pos(w.toggle,15 if narrow else 232,24,42,42)
        top = 73 if short else 89
        step = 38 if short else 48
        y = top+2*step+(27 if short else 62)
        for b,by in zip((w.new,self.search,*self.nav,w.access),(top,top+step+8,y,y+step,y+2*step,H-60)):
            pos(b,12 if narrow else 18,by,48 if narrow else 255,step-2 if b==w.new else step-3)
            if not hasattr(b,'full'):
                b.full = b.text()
                b.setToolTip(b.full.strip())
            b.setText('' if narrow else b.full)
        pos(self.group,31,y-29,232,22)
        history = y+3*step+(25 if short else 54)
        pos(self.today,31,history-29,230,22)
        bottom = H-200
        if not w.control_stop.isHidden():
            bottom -= 40
            pos(w.control_stop,4,bottom,sw-8,36)
        if not w.find.isHidden():
            pos(w.find,18,history,255,38)
            history += 42
        pos(w.list,18,history,255,bottom-history-8)
        pos(self.card,10 if narrow else 18,H-200,52 if narrow else 255,124)
        pos(w.screen_status,3 if narrow else 14,9,46 if narrow else 210,35)
        w.screen_status.setText('' if narrow else '  Экран')
        pos(self.dot,233,24,7,7)
        pos(self.status,15,44,226,20)
        pos(w.stop_screen,5 if narrow else 15,77,42 if narrow else 225,34)
        w.stop_screen.setText('' if narrow else '  '+w.stop_screen.toolTip())
        pos(self.header,0,0,W,74)
        self.reopen.setVisible(w.sidebar.isHidden())
        pos(self.reopen,4,16,38,42)
        left = 48 if w.sidebar.isHidden() else 26
        crumb = w.project.sizeHint().width()+8
        pos(w.project,left,14,crumb,46)
        pos(self.divider,left+crumb+8,14,15,46)
        pos(w.title,left+crumb+30,14,W-crumb-305,46)
        pos(self.local,W-226,17,108,40)
        pos(self.sep,W-107,27,1,19)
        pos(w.export_btn,W-94,16,36,42)
        pos(self.more,W-58,16,36,42)
        shift = self.preview if w.width()>=1120 else 0
        area = W-432*shift
        width = min(820-64*shift,area-50)
        x = (area-width)/2
        lines = min(6,max(1,w.input.document().documentLayout().documentSize().height()))
        extra = 25*(lines-1)+(0 if w.tray.isHidden() else w.tray.height()+6)
        mw = min(220,width-205,w.model_picker.fontMetrics().horizontalAdvance(w.model_picker.currentText())+30)
        tw = w.thinking_picker.fontMetrics().horizontalAdvance(w.thinking_picker.currentText())+30
        # Opening a document preview can leave only 346 pixels for the bar.
        # Keep the two full mode names, attachment excerpts and send key usable.
        stacked = 92+mw+tw+(129 if not w.chip.isHidden() else 0)>width-128
        if stacked:
            extra+=40
        h = 142+extra
        y = H-205-(1-self.chat)*(123 if not short else 98)-extra
        pos(self.panel,x,y,width,h)
        pos(w.tray,20,10,width-40,w.tray.height())
        pos(w.input,25,25+(0 if w.tray.isHidden() else w.tray.height()+6),width-50,44+25*(lines-1))
        pos(w.add,20,h-57,35,35)
        pos(w.model_picker,72,h-60,mw,40)
        pos(self.chevron,72+mw-23,h-48,16,16)
        tx,ty = (24,h-102) if stacked else (92+mw,h-60)
        self.mode_divider.setVisible(not stacked)
        pos(self.mode_divider,79+mw,h-48,1,16)
        pos(w.thinking_picker,tx,ty,tw,40)
        pos(self.thinking_chevron,tx+tw-23,ty+12,16,16)
        pos(w.chip,tx+tw+8,ty+3,120,34)
        pos(self.mic,width-123,h-60,38,40)
        inset = round(2*self.pressed)
        pos(w.go,width-63+inset,h-62+inset,44-2*inset,44-2*inset)
        if w.job is None:
            w.go.setEnabled(bool(w.input.toPlainText().strip() or w.paths()))
        pos(self.safe,x,H-46,width,20)
        pos(w.notice,x,y+h+1,width,38)
        self.safe.setVisible(not w.notice.text())
        w.notice.setVisible(bool(w.notice.text()))
        pos(self.home,0,74,W,H-74)
        self.fades[self.home].setEnabled(0<self.chat<.55)
        self.fades[self.home].setOpacity(1-ease(0,.55,self.chat))
        self.home.move(0,74-round(26*min(1,self.chat/.55)))
        self.home.setVisible(self.chat<.55)
        if self.chat<.55 and not w.effects['reduce'] and not w.isMinimized() and w.moon.isVisible() and not w.moon.clock.isActive():
            w.moon.clock.start()
        self.quick.setVisible(not w.notice.text() and not w.paths())
        pos(self.quick,0,y+80,W,62)
        hello = y-210
        scale = min(1,max(.28,(hello-95)/267),W/1000)
        self.hello.setVisible(hello>=110)
        self.sub.setVisible(hello>=110)
        self.hello.setAlignment(Qt.AlignCenter)
        self.sub.setAlignment(Qt.AlignCenter)
        pos(self.hello,0,hello-4,W,65)
        pos(self.sub,0,hello+67,W,28)
        w.moon.scale = scale
        w.moon.setVisible(hello>=155)
        pos(w.moon,(W-1190*scale)/2,hello-386*scale,1190*scale,430*scale)
        pos(w.view,0,112,area,y-122)
        # Keep the conversation centred and the native scrollbar against the window edge.
        gutter = max(35,round(x))
        w.view.setViewportMargins(gutter,0,max(0,gutter-w.view.verticalScrollBar().sizeHint().width()),0)
        self.requests.arrange(round(y-122),self.chat>=.55 and not self.files.items)
        w.view.setVisible(self.chat>=.55)
        pos(w.older,x,75,width,35)
        pos(w.copy,x+width-40,76,40,32)
        if self.files.items:
            self.fades[self.files.thread].setOpacity(self.results*ease(.4,.95,self.chat))
        self.files.layout(x,width,y,H,W)
        if not self.files.items and self.chat>=.55 and w.job and w.job.args and not w.partial:
            self.loader.setText(w.state.text())
            self.loader.setGeometry(round(x),round(y-55),round(width),43)
            self.loader.show()
        else:
            self.loader.hide()

    def send_icon(self,busy):
        if busy and not self.w.effects['reduce']:
            self.pressed = 1.
            self.transition('pressed',0.,.2)
        glyph(self.w.go,'pause' if busy else 'arrow',24,'#171427')
        self.w.go.setAccessibleName('Остановить' if busy else 'Отправить')
