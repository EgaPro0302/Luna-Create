"""Small animated surfaces for the desktop shell."""
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QPropertyAnimation, QEasingCurve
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
        self.clock = QTimer(self,interval=50)
        self.clock.timeout.connect(self.tick)

    def showEvent(self,event):
        self.clock.start()

    def hideEvent(self,event):
        self.clock.stop()

    def tick(self):
        self.angle = (self.angle+1)%360
        self.update()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width()/2,self.height()/2)
        p.scale(self.width()/160,self.height()/160)
        glow = QRadialGradient(0,0,80)
        glow.setColorAt(0,QColor(153,89,255,140))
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
        self.setMinimumSize(169,88)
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


def constellation():
    """Only the central illustration uses Quick. Keep the widget path for minimal builds."""
    import os
    from PySide6.QtCore import QUrl
    if not os.getenv('LUNA_NO_QUICK'):
        try:
            from PySide6.QtQuickWidgets import QQuickWidget
        except ImportError:
            return Orbit(156)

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
        sky.setAttribute(Qt.WA_AlwaysStackOnTop)
        sky.setSource(QUrl.fromLocalFile(str(ASSETS/'Orbit.qml')))
        if sky.status()==QQuickWidget.Ready:
            return sky
        sky.deleteLater()
    return Orbit(156)
