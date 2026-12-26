"""Luna-Kit cold start. All geometry follows the live widgets and monotonic clock."""
from time import monotonic
from PySide6.QtCore import Qt,QTimer,QEvent,QPoint,QRectF
from PySide6.QtGui import QPainter,QColor,QFont
from PySide6.QtWidgets import QWidget,QApplication


def ease(a,b,t):
    v = max(0,min(1,(t-a)/(b-a)))
    return v*v*v*(10+v*(-15+6*v))


def timeline(elapsed,ready=None):
    """Model loading and audio do not gate the transition to an interactive window."""
    return min(2.81,max(0,elapsed))


class Intro(QWidget):
    def __init__(self,host,options=None):
        super().__init__(host)
        self.host = host
        self.options = options or preferences(host.settings)
        self.volume = self.options['launchVolume'] if self.options['launchAudio'] else 0
        self.reduced = self.options['reduce']
        self.t = 0.
        self.started = None
        self.closed = False
        self.images = {}
        self.timer = QTimer(self,timerType=Qt.PreciseTimer,interval=16)
        self.timer.timeout.connect(self.tick)
        self.setGeometry(host.rect())
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        QApplication.instance().installEventFilter(self)
        self.show()
        self.raise_()
        self.setFocus()
        self.timer.start()

    def eventFilter(self,obj,event):
        if self.closed:
            return False
        if obj==self.host and event.type()==QEvent.Resize:
            self.setGeometry(self.host.rect())
            self.images.clear()
        if event.type()==QEvent.KeyPress and isinstance(obj,QWidget) and obj.window()==self.host:
            skip = event.key()==Qt.Key_Escape
            self.finish(True)
            if not skip and obj is self:
                QApplication.sendEvent(self.host.input,event)
            return skip or obj is self
        return False

    def mousePressEvent(self,event):
        self.finish(True)

    def tick(self):
        if self.closed or not self.host.isVisible():
            return
        if self.host.isMinimized():
            self.finish(True)
            return
        if self.started is None:
            self.started = monotonic()
            if self.volume and not self.reduced:
                self.host.sound.play('arrival',self.volume)
        self.t = timeline(monotonic()-self.started)
        if self.t>=2.81 or self.reduced:
            self.finish(False)
        else:
            self.update()

    def finish(self,skip):
        if self.closed:
            return
        self.closed = True
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)
        if skip:
            self.host.sound.stop()
        self.host.moon.origin = self.started or monotonic()
        self.host.moon.seconds = self.t
        self.host.intro = None
        self.host.input.setFocus()
        self.images.clear()
        self.hide()
        self.deleteLater()

    def paintEvent(self,event):
        from .kit import sky
        w = self.host
        kit = w.kit
        t = self.t
        with QPainter(self) as p:
            p.fillRect(self.rect(),QColor('#131417'))
            v = ease(1.42,2.52,t)
            target = w.moon.mapTo(w,QPoint(round(w.moon.width()/2),round(w.moon.scale*261)))
            x = self.width()/2
            y = self.height()/2-56
            p.save()
            p.translate(x+(target.x()-x)*v,y+(target.y()-y)*v)
            scale = (.68+.46*ease(0,.74,t))*(1-v)+w.moon.scale*v
            p.scale(scale,scale)
            p.setOpacity(ease(0,.44,t)*(1-v if w.history or w.moon.isHidden() else 1))
            sky(p,t,True)
            p.restore()
            f = ease(.36,1.03,t)
            font = QFont('Manrope')
            font.setBold(True)
            font.setPixelSize(56)
            font.setLetterSpacing(QFont.AbsoluteSpacing,12-14*f)
            p.setFont(font)
            p.setPen(QColor('#f8f6ff'))
            p.setOpacity(f*(1-ease(1.40,1.87,t)))
            p.drawText(QRectF(0,y+141+16*(1-f)-20*v,self.width(),73),Qt.AlignCenter,'Luna')
            for widget,start,dx,dy in ((w.sidebar,1.64,-48,0),(kit.header,1.83,0,-12),
                    (kit.hello,2,0,20),(kit.sub,2,0,20),(w.view,2,0,12),
                    (kit.panel,2.08,0,24),(kit.quick,2.19,0,18),(kit.safe,2.25,0,6)):
                k = ease(start,start+.56,t)
                if k and widget.isVisible():
                    if widget not in self.images:
                        self.images[widget] = widget.grab()
                    p.setOpacity(k)
                    p.drawPixmap(widget.mapTo(w,QPoint())+QPoint(round(dx*(1-k)),round(dy*(1-k))),
                                 self.images[widget])


def preferences(settings):
    defaults = dict(launch=True,launchAudio=True,launchVolume=45,uiAudio=False,uiVolume=25,
                    reduce=False,quality=0)
    return {key:settings.value('effects/'+key,default,type=type(default)) for key,default in defaults.items()}
