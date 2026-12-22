"""Small animated surfaces for the desktop shell."""
from PySide6.QtCore import Qt, QTimer, QRectF, QPointF, QPropertyAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QRadialGradient, QColor, QPen, QLinearGradient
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
        self.logo.render(p,QRectF(-45,-45,90,90))
        p.rotate(self.angle)
        p.setPen(QPen(QColor(192,148,255,90),1.3))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(),61,61)
        p.drawArc(QRectF(-69,-69,138,138),180*16,80*16)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#f2dcff'))
        p.drawEllipse(QPointF(61,0),3,3)
        p.end()


class Shortcut(QPushButton):
    def __init__(self,caption,detail,slot):
        super().__init__()
        self.setObjectName('shortcut')
        self.setAccessibleName(caption)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumSize(204,82)
        box = QVBoxLayout(self)
        box.setContentsMargins(17,12,17,12)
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
