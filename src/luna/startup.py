"""Time-based native launch layer, sharing the live window and its model job."""
from math import sin,cos,exp,pi
from random import Random
from time import monotonic
from PySide6.QtCore import Qt,QTimer,QPointF,QRectF,QEvent,QPoint
from PySide6.QtGui import (QPainter,QPen,QColor,QRadialGradient,QLinearGradient,
                           QFont,QPainterPath,QPixmap)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget,QApplication,QGraphicsOpacityEffect
from .router import ASSETS


def ease(a,b,t):
    v=max(0,min(1,(t-a)/(b-a)))
    return v*v*v*(10+v*(-15+6*v))


def bell(t,center,width):
    return exp(-((t-center)/width)**2)


def timeline(elapsed,ready):
    # At most 45 seconds in the overlay. Model startup itself remains cancellable.
    end=min(45,elapsed if ready is None else ready)
    return elapsed-max(0,min(elapsed,end)-4.5)


def glow(p,x,y,w,h,color,amount):
    if amount<.002 or w<.1 or h<.1:
        return
    p.save()
    p.translate(x,y)
    p.scale(w,h)
    g=QRadialGradient(0,0,1)
    c=QColor(color)
    for pos,a in ((0,1),(.26,.65),(.62,.16),(1,0)):
        c.setAlphaF(min(1,a*amount*.35))
        g.setColorAt(pos,c)
    p.setBrush(g)
    p.setPen(Qt.NoPen)
    p.drawEllipse(QPointF(),1,1)
    p.restore()


class Entrance(QGraphicsOpacityEffect):
    """Move the widget painting without changing its layout or hit targets."""
    def draw(self,painter):
        v=1-self.opacity()
        painter.save()
        painter.translate(0,12*v)
        if self.parent().objectName()=='shortcut':
            painter.translate(self.parent().width()*.02*v,0)
            painter.scale(1-.04*v,1-.04*v)
        super().draw(painter)
        painter.restore()


class Intro(QWidget):
    def __init__(self,host,options=None):
        super().__init__(host)
        self.host=host
        self.options=options or preferences(host.settings)
        self.volume=self.options['launchVolume'] if self.options['launchAudio'] else 0
        self.reduced=self.options['reduce']
        self.quality=self.options['quality'] or 3
        self.logo=QSvgRenderer(str(ASSETS/'luna.svg'),self)
        rng=Random(43)
        self.stars=[(rng.random(),rng.random(),rng.random(),rng.random()) for _ in range(550)]
        self.background=None
        self.layers=[]
        self.started=self.ready=None
        self.glide=False
        self.elapsed=self.t=0
        self.closed=False
        self.deltas=[]
        self.last=0
        self.timer=QTimer(self,timerType=Qt.PreciseTimer,interval=16)
        self.timer.timeout.connect(self.tick)
        self.setGeometry(host.rect())
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAutoFillBackground(False)
        self.moon=host.moon
        self.quick=getattr(self.moon,'rootObject',lambda:None)()
        if self.quick is not None:
            self.quick.setProperty('inIntro',True)
            self.quick.setProperty('hideDisk',not self.reduced)
            self.quick.setOpacity(0)
        else:
            self.moon.sync(0,0,True)
        for widget,delay in host.entrance:
            if widget.graphicsEffect():
                continue
            effect=(QGraphicsOpacityEffect if self.reduced else Entrance)(widget)
            effect.setOpacity(0)
            widget.setGraphicsEffect(effect)
            self.layers.append((widget,effect,delay))
        QApplication.instance().installEventFilter(self)
        self.show()
        self.raise_()
        self.setFocus()
        self.timer.start()

    def eventFilter(self,obj,event):
        if self.closed:
            return False
        kind=event.type()
        if obj==self.host and kind==QEvent.Resize:
            self.setGeometry(self.host.rect())
        if kind in (QEvent.KeyPress,QEvent.ShortcutOverride,QEvent.Shortcut) and isinstance(obj,QWidget) and obj.window()==self.host:
            if kind==QEvent.KeyPress and event.key()==Qt.Key_Escape:
                self.finish(True)
            event.accept()
            return True
        return False

    def tick(self):
        if self.closed or not self.host.isVisible():
            return
        now=monotonic()
        if self.started is None:
            self.started=now
            self.host.sound.play('rise',self.volume)
        self.elapsed=now-self.started
        if self.ready is None and not self.host.job:
            self.ready=self.elapsed
        self.t=timeline(self.elapsed,self.ready)
        if self.t>=4.5 and not self.glide and (self.ready is not None or self.elapsed>=45):
            self.glide=True
            if self.t<5:
                self.host.sound.play('glide',self.volume)
        if self.t>=6.86:
            self.finish(False)
            return
        if self.host.isMinimized():
            self.timer.setInterval(140)
            self.last=0
            return
        self.timer.setInterval(16)
        if self.last:
            self.deltas.append((now-self.last)*1000)
            if not self.options['quality'] and len(self.deltas)%30==0:
                if sum(self.deltas[-30:])/30>24:
                    self.quality=max(1,self.quality-1)
        self.last=now
        for widget,effect,delay in self.layers:
            if widget.graphicsEffect()==effect:
                effect.setOpacity(ease(delay,delay+.78,self.t))
        if self.quick is not None and self.t>=6.15:
            self.quick.setProperty('clockSeconds',self.elapsed)
        self.opacity(ease(6.15,6.83,self.t))
        self.update()

    def opacity(self,value):
        if self.quick is not None:
            self.quick.setOpacity(value)
        else:
            self.moon.sync(self.elapsed,value,not self.reduced)

    def finish(self,skip):
        if self.closed:
            return
        self.closed=True
        QApplication.instance().removeEventFilter(self)
        self.timer.stop()
        if skip:
            self.host.sound.stop()
        self.opacity(1)
        if self.quick is None:
            self.moon.resume()
        else:
            self.quick.setProperty('hideDisk',False)
            self.quick.setProperty('inIntro',False)
        for widget,effect,_ in self.layers:
            if widget.graphicsEffect()==effect:
                widget.setGraphicsEffect(None)
        self.hide()
        self.host.intro=None
        self.host.input.setFocus()
        self.deleteLater()

    def orbit(self,p,t,r,front):
        born=ease(.21,1.31,t)
        if not born:
            return
        energy=1-ease(.76,2.88,t)
        tilt=-.247-.72*energy+energy*.32*sin(2*t)
        speed=7.6*exp(-1.28*max(0,t-.24))
        for i,col in enumerate(('#bcafff','#8baaff','#e9bbff')):
            radius=r*(2.28,2.97,3.69)[i]*born*(1-.113*energy)*(1+energy*(.08-.055*i))
            h=(3.04,5.34,.66)[i]-t*(1.11,.88,.69)[i]+speed
            k=.225+energy*(.37-.088*i)
            theta=tilt+energy*(i-1)*.52
            st,ct=sin(theta),cos(theta)
            length=2*pi*min(1,(t-.21)*.72)
            n=52+self.quality*24
            # Draw only the segments on this side of the lunar disk.
            line=QPainterPath()
            trail=[]
            previous=None
            for j in range(n+1):
                a=h+length*j/n
                d=radius/(1-.15*sin(a)*energy)
                u,v=d*cos(a),d*sin(a)*k
                point=QPointF(u*ct-v*st,u*st+v*ct)
                if not j:
                    pos=point
                    previous=point
                    continue
                if (sin(a-length/(2*n))>=0)==front:
                    if previous is not None:
                        line.moveTo(previous)
                    if j<=n//6:
                        trail.append((j,line.currentPosition(),point))
                    line.lineTo(point)
                    previous=None
                else:
                    previous=point
            p.setBrush(Qt.NoBrush)
            if front:
                p.setPen(QPen(QColor(91,45,157,66),max(3,r*.033)))
                p.drawPath(line)
            color=QColor(231,217,255,185-28*i) if front else QColor(191,159,255,100-19*i)
            p.setPen(QPen(color,max(1.5,r*.013) if front else 1.5))
            p.drawPath(line)
            for j,start,end in trail:
                color=QColor(col)
                color.setAlphaF((1-j/(n//6))*(.36+.6*energy))
                p.setPen(QPen(color,1.5+energy*1.6))
                p.drawLine(start,end)
            if (sin(h)>=0)!=front:
                continue
            s=(1+.3*sin(h))*(1+energy*.65)
            glow(p,pos.x(),pos.y(),52*s,52*s,col,.68)
            glow(p,pos.x(),pos.y(),18*s,18*s,'#ffffff',1)
            p.setPen(Qt.NoPen)
            p.setBrush(Qt.white)
            p.drawEllipse(pos,5*s,5*s)

    def sphere(self,p,t,r):
        u=ease(.83,2.55,t)
        if u<=0:
            return
        p.save()
        p.setOpacity(p.opacity()*ease(.9,1.99,t))
        p.scale(r/200,r/200)
        pulse=bell(t,2.39,.27)
        glow(p,0,0,450,450,'#764eff',.43+.22*pulse)
        glow(p,-100,90,280,280,'#557bff',.4)
        g=QRadialGradient(75,-90,325)
        for a,c in ((0,'#b3a5ff'),(.4,'#785de2'),(.8,'#473399'),(1,'#291c64')):
            g.setColorAt(a,c)
        p.setBrush(g)
        p.setPen(QPen(QColor('#dacaff'),2))
        p.drawEllipse(QPointF(),200,200)
        disk=QPainterPath()
        disk.addEllipse(QPointF(),200,200)
        cut=QPainterPath()
        cut.addEllipse(QPointF(86*u,-58*u),201.6-41.4*u,201.6-41.4*u)
        pearl=QLinearGradient(-109,-167,96,189)
        pearl.setColorAt(0,QColor('white'))
        pearl.setColorAt(1,QColor('#c7baff'))
        p.fillPath(disk.subtracted(cut),pearl)
        if self.quality>=3:
            glow(p,-126,105,130,110,'#cab6ff',.4*bell(t,2.2,.6))
        p.save()
        p.setClipPath(disk)
        glow(p,-260+520*ease(1.37,2.8,t),0,74,330,'#fffaff',.46*bell(t,2.2,.39))
        p.restore()
        p.save()
        p.setOpacity(p.opacity()*ease(1.94,2.85,t))
        self.logo.render(p,QRectF(-261,-261,522,522))
        p.restore()
        for x,y,a in ((56,-21,2.4),(161,-152,2.72)):
            flash=bell(t,a,.16)
            glow(p,x,y,120,120,'#fff5ff',flash)
            glow(p,x,y,210,4,'#ffffff',flash)
        p.restore()

    def paintEvent(self,event):
        p=QPainter(self)
        try:
            self.scene(p)
        finally:
            p.end()

    def scene(self,p):
        p.setRenderHint(QPainter.Antialiasing)
        t=self.t
        w,h=self.width(),self.height()
        scale=min(w/1920,h/1080)
        if not scale:
            return
        z=ease(4.59,6.19,t)
        sky=1-ease(4.68,6.42,t)
        p.setOpacity(sky)
        if self.background is None or self.background.size()!=self.size():
            self.background=QPixmap(self.size())
            self.background.fill(QColor('#191a1e'))
            with QPainter(self.background) as back:
                glow(back,w/2,h*.46,w*.59,h*.75,'#393441',.65)
        if sky:
            p.drawPixmap(0,0,self.background)
        if sky and not self.reduced:
            p.setPen(Qt.NoPen)
            for x,y,v,a in self.stars[:self.quality*105]:
                alpha=round((.62+.36*sin(a*22+self.elapsed*1.4))*v*195*ease(0,.8,t))
                p.setBrush(QColor(214,211,255,alpha))
                p.drawEllipse(QPointF(x*w+sin(a*25+t)*2,y*h),.35+v*scale,.35+v*scale)
        target=self.moon if self.moon.isVisible() else self.host.brand_logo
        point=target.mapTo(self.host,QPoint(0,0))
        tx,ty=point.x()+target.width()/2,point.y()+target.height()/2
        y0=h/2-90*scale*ease(1.82,3.18,t)
        base=scale*(219-25*ease(1.17,3.67,t)+6*bell(t,2.5,.29))
        end=58 if target==self.moon else 15
        if self.reduced:
            z=0
        p.translate(w/2+(tx-w/2)*z,y0+(ty-y0)*z)
        p.scale(scale,scale)
        r=(base*(1-z)+end*z)/scale
        mix=1-ease(6.15,6.83,t)
        p.setOpacity(mix)
        flash=bell(t,.48,.26)
        glow(p,0,0,610,510,'#6e46ff',.5*ease(0,1,t)+.48*flash)
        glow(p,0,0,180,180,'#c7a2ff',flash)
        glow(p,0,0,440,9,'#b5baff',flash)
        glow(p,0,0,130,130,'#e1caff',flash)
        glow(p,0,0,78,78,'#ffffff',flash)
        if flash>.01:
            p.setBrush(QColor(255,255,255,int(255*flash)))
            p.setPen(Qt.NoPen)
            p.drawEllipse(QPointF(),39*flash,39*flash)
        motion=self.elapsed if not self.reduced else min(t,2.9)
        self.orbit(p,motion,r,False)
        if .24<t<3.36 and not self.reduced:
            p.setPen(Qt.NoPen)
            for l,j,v,a in self.stars[:self.quality*98]:
                phi=ease(.22,2.54,t)*5.82-t*4.06+int(3*a)*2*pi/3+l*4.85
                rho=r*ease(.19,1.49,t)*(.09+3.46*l+.7*(j-.5))
                light=ease(.2,.8,t)*(1-ease(1.5+v,2.33+v,t))
                p.setBrush(QColor(209,190,255,int(190*v*light)))
                p.drawEllipse(QPointF(rho*cos(phi),rho*sin(phi)*.66+(j-.5)*53),1+v,1+v)
        if not self.reduced and target==self.moon and t>6.15:
            # One solid disk throughout the handoff, even while the two layers crossfade.
            p.save()
            p.setOpacity(1)
            self.logo.render(p,QRectF(-1.305*r,-1.305*r,2.61*r,2.61*r))
            p.restore()
        else:
            self.sphere(p,motion,r)
        if not self.reduced and target==self.moon and t>6.15:
            p.setOpacity(1)
        self.orbit(p,motion,r,True)
        if 2.52<t<5.16:
            for title,start,size,dy in [('Luna',2.52,86,152),('ваш ИИ-помощник',2.7,35,214)]:
                show=ease(start,start+.65,t)
                p.setOpacity(show*(1-ease(4.55,5.16,t)))
                p.setFont(self.font_for(size))
                p.setPen(QColor('#faf8ff' if size>40 else '#ded7ff'))
                p.drawText(QRectF(-450,r+dy-size+24*(1-show),900,size*1.35),Qt.AlignCenter,title)
            if self.ready is None and self.elapsed>5.3:
                p.setOpacity(ease(5.3,6,self.elapsed))
                p.setFont(self.font_for(24))
                p.drawText(QRectF(-450,r+255,900,50),Qt.AlignCenter,'Подготовка модели…')

    @staticmethod
    def font_for(size):
        font=QFont('Inter')
        font.setPixelSize(size)
        font.setBold(size>40)
        return font


def preferences(settings):
    defaults=dict(launch=True,launchAudio=True,launchVolume=45,uiAudio=False,uiVolume=25,
                  reduce=False,quality=0)
    return {key:settings.value('effects/'+key,default,type=type(default)) for key,default in defaults.items()}
