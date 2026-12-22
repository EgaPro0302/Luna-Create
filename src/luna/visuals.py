"""Small animated surfaces for the desktop shell."""
from PySide6.QtCore import QVariantAnimation, Qt, QTimer, QRectF, QPointF, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QRadialGradient, QColor, QPen
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget, QGraphicsOpacityEffect, QPushButton, QVBoxLayout, QLabel
from .router import ASSETS


class Orbit(QWidget):
    def __init__(self,size):
        super().__init__()
        self.setFixedSize(size,size)
        self.logo = QSvgRenderer(str(ASSETS/'luna.svg'),self)
        self.angle = 0
        self.mode='idle'
        self.reduced=False
        self.velocity=1
        self.flash=QTimer(self,singleShot=True,interval=650)
        self.flash.timeout.connect(lambda:self.state('idle',self.reduced))
        self.clock = QTimer(self,interval=50)
        self.clock.timeout.connect(self.tick)

    def showEvent(self,event):
        self.clock.start()

    def hideEvent(self,event):
        self.clock.stop()

    def state(self,mode,reduced):
        self.flash.stop()
        self.mode=mode
        self.reduced=reduced
        if mode in ('complete','error'):
            self.flash.start()
        self.update()

    def tick(self):
        if self.reduced:
            return
        self.velocity+=.12*((3 if self.mode=='thinking' else 2 if self.mode=='generating' else 1)-self.velocity)
        self.angle = (self.angle+self.velocity)%360
        self.update()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width()/2,self.height()/2)
        p.scale(self.width()/160,self.height()/160)
        glow = QRadialGradient(0,0,80)
        from math import radians,cos,sin
        wave=sin(radians(4*self.angle))
        alpha=135+18*wave if self.mode=='idle' else 200+49*wave if self.mode=='generating' else 225
        if self.mode=='complete':
            alpha=140+110*sin(self.flash.remainingTime()/650*3.14159)
        glow.setColorAt(0,QColor(253,87,135,200) if self.mode=='error' else QColor(153,89,255,int(alpha*.28)))
        glow.setColorAt(1,QColor(130,58,250,0))
        p.setPen(Qt.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(),80,80)
        from math import radians,cos,sin
        theta = radians(self.angle*2)
        p.rotate(-24)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(192,148,255,110),1))
        ring = QRectF(-74,-21,148,42)
        p.drawArc(ring,0,180*16)
        p.rotate(24)
        self.logo.render(p,QRectF(-60,-60,120,120))
        p.rotate(-24)
        p.setPen(QPen(QColor(222,198,255,170),1.6))
        p.drawArc(ring,180*16,180*16)
        z = sin(theta)
        if z>0 or abs(cos(theta))>.65:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor('#fff2ff'))
            p.drawEllipse(QPointF(74*cos(theta),21*z),3+z,3+z)
        p.end()


class Shortcut(QPushButton):
    def __init__(self,caption,detail,slot):
        super().__init__()
        self.setObjectName('shortcut')
        self.setAccessibleName(caption)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(174,72)
        box = QVBoxLayout(self)
        box.setContentsMargins(13,10,13,10)
        for text,kind in ((caption,'actionTitle'),(detail,'hint')):
            label = QLabel(text,objectName=kind)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            box.addWidget(label)
        self.clicked.connect(slot)


def fade(widget):
    effect = QGraphicsOpacityEffect(widget)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect,b'opacity',effect)
    animation.setDuration(210)
    animation.setStartValue(.35)
    animation.setEndValue(1.)
    animation.setEasingCurve(QEasingCurve.OutCubic)
    animation.finished.connect(lambda:widget.setGraphicsEffect(None))
    animation.start()


class Starfield(Orbit):
    """Composite into the parent backing store. No separate transparent GPU surface."""
    def __init__(self):
        super().__init__(156)
        self.setFixedSize(520,184)
        self.clock.setInterval(32)
        self.seconds=0.
        self.in_intro=False
        self.hide_disk=False
        self.strength=1.
        self.last=None
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WA_OpaquePaintEvent,False)

    def sync(self,seconds,strength,hide_disk):
        self.in_intro=True
        self.seconds=seconds
        self.last=None
        self.strength=strength
        self.hide_disk=hide_disk
        self.update()

    def resume(self):
        self.in_intro=False
        self.hide_disk=False
        self.strength=1.
        self.last=None
        self.update()

    def tick(self):
        from time import monotonic
        if self.reduced or self.in_intro or self.window().isMinimized():
            self.last=None
            return
        now=monotonic()
        speed={'thinking':2.8,'generating':2}.get(self.mode,1.)
        self.velocity+=.16*(.4*speed-self.velocity)
        if self.last is not None:
            self.seconds+=min(.06,now-self.last)*self.velocity
        self.last=now
        self.update()

    def paintEvent(self,event):
        if not self.strength:
            return
        from math import cos,sin,pi
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setOpacity(self.strength)
            p.translate(self.width()/2,self.height()/2)
            p.setPen(Qt.NoPen)
            if not self.in_intro:
                p.scale(.67,.67)
            t=self.seconds
            for i in range(12 if self.in_intro else 0):
                alpha=round(96+72*cos(i*2.7+t*.45))
                p.setBrush(QColor(210,193,255,alpha))
                radius=1.35 if i%8==0 else .7
                p.drawEllipse(QPointF((i*97+31)%512-260,(i*i*19+21*i)%164-82),radius,radius)
            light=QRadialGradient(0,0,90)
            pulse=sin(pi*self.flash.remainingTime()/650) if self.flash.isActive() else 0
            alpha=140+18*sin(t*1.35)+55*pulse
            if self.mode in ('thinking','generating'):
                alpha+=45+26*sin(t*3)
            light.setColorAt(0,QColor(255 if self.mode=='error' else 159,94,255,int(alpha*.28)))
            light.setColorAt(1,QColor(130,58,250,0))
            p.setBrush(light)
            p.drawEllipse(QPointF(),90,90)
            # Positive screen Y is the near half of each inclined orbit.
            for front in (False,True):
                if front:
                    if self.hide_disk:
                        break
                    self.logo.render(p,QRectF(-75.7,-75.7,151.4,151.4))
                p.save()
                p.rotate(-14.15)
                for i,rx in enumerate((132,172,214)):
                    ry=rx*.225
                    rect=QRectF(-rx,-ry,2*rx,2*ry)
                    p.setBrush(Qt.NoBrush)
                    if front:
                        p.setPen(QPen(QColor(91,45,157,66),2.6))
                        p.drawArc(rect,180*16,180*16)
                    color=QColor(231,217,255,185-28*i) if front else QColor(191,159,255,100-19*i)
                    p.setPen(QPen(color,1.2 if front else 1))
                    p.drawArc(rect,180*16 if front else 0,180*16)
                    a=(3.04,5.34,.66)[i]-t*(1.11,.88,.69)[i]
                    if (sin(a)>=0)!=front:
                        continue
                    pos=QPointF(rx*cos(a),ry*sin(a))
                    p.setPen(Qt.NoPen)
                    star=QRadialGradient(pos,12)
                    star.setColorAt(0,QColor('#f6eeff'))
                    star.setColorAt(.32,QColor(184,151,255,105))
                    star.setColorAt(1,QColor(157,111,255,0))
                    p.setBrush(star)
                    p.drawEllipse(pos,12,12)
                    p.setBrush(QColor('#fffaff'))
                    p.drawEllipse(pos,2.4,2.4)
                p.restore()


def constellation():
    """Use native widget painting by default, including on KDE Wayland."""
    import os
    from PySide6.QtCore import QUrl
    if os.getenv('LUNA_USE_QUICK')=='1' and not os.getenv('LUNA_NO_QUICK'):
        try:
            from PySide6.QtQuickWidgets import QQuickWidget
        except ImportError:
            return Starfield()

        class Sky(QQuickWidget):
            def showEvent(self,event):
                super().showEvent(event)
                self.rootObject().setProperty('playing',True)

            def hideEvent(self,event):
                self.rootObject().setProperty('playing',False)
                super().hideEvent(event)

        sky=Sky()
        sky.setFixedSize(520,184)
        sky.setClearColor(Qt.transparent)
        sky.setAttribute(Qt.WA_AlwaysStackOnTop,False)
        sky.setSource(QUrl.fromLocalFile(str(ASSETS/'Orbit.qml')))
        if sky.status()==QQuickWidget.Ready:
            return sky
        sky.deleteLater()
    return Starfield()


class MotionButton(QPushButton):
    """Hover light, independent of layout and existing button styles."""
    def __init__(self,title):
        super().__init__(title)
        self.light=QVariantAnimation(self,duration=155)
        self.light.setStartValue(0.)
        self.light.setEndValue(1.)
        self.light.valueChanged.connect(self.update_light)

    def update_light(self,value):
        self.update()

    def move_light(self,value):
        if getattr(self.window(),'effects',{}).get('reduce'):
            return
        self.light.stop()
        self.light.setStartValue(self.light.currentValue() or 0.)
        self.light.setEndValue(value)
        self.light.start()

    def enterEvent(self,event):
        super().enterEvent(event)
        self.move_light(1.)

    def leaveEvent(self,event):
        super().leaveEvent(event)
        self.move_light(0.)

    def paintEvent(self,event):
        super().paintEvent(event)
        value=self.light.currentValue()
        if value and self.isEnabled():
            with QPainter(self) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(192,148,255,int(value*(40 if self.isDown() else 22))))
                painter.drawRoundedRect(self.rect(),6,6)
