"""Prompt index for the current conversation, including older unloaded messages."""
from bisect import bisect_right
from PySide6.QtCore import Qt,QTimer,QPoint,QEvent
from PySide6.QtGui import QColor,QPainter,QPolygon,QPixmap,QIcon
from PySide6.QtWidgets import QWidget,QFrame,QLabel,QPushButton


class Requests(QWidget):
    step = 12

    def __init__(self,w,body):
        super().__init__(body)
        self.w = w
        self.items = []
        self.first = 0
        self.hover = -1
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName('Перейти к запросу')
        self.hide()
        self.delay = QTimer(self,interval=160,singleShot=True)
        self.delay.timeout.connect(self.dismiss)
        self.card = QFrame(body,objectName='promptPreview')
        self.card.setStyleSheet('#promptPreview{background:#2d2c32;border:1px solid #414047;border-radius:13px}')
        self.card.setCursor(Qt.PointingHandCursor)
        self.card.hide()
        self.card.installEventFilter(self)
        self.lines = []
        for y,color in [(9,'#f6f5fa'),(35,'#b2b0ba'),(55,'#b2b0ba')]:
            label = QLabel(self.card)
            label.setTextFormat(Qt.PlainText)
            label.setStyleSheet(f'background:transparent;color:{color};font:13px Inter;padding:0;border:0')
            label.setGeometry(13,y,270 if y==9 else 298,21)
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.lines.append(label)
        self.pin = QPushButton(self.card)
        self.pin.setGeometry(284,5,32,31)
        self.pin.setStyleSheet('QPushButton{background:transparent;border:0} QPushButton:hover{background:#424049;border-radius:7px}')
        self.pin.clicked.connect(self.bookmark)
        w.view.verticalScrollBar().valueChanged.connect(self.track)

    def refresh(self):
        self.dismiss()
        w = self.w
        self.items = [(i,mid) for i,(mid,) in enumerate(w.db.execute(
            'SELECT id FROM messages WHERE chat=? ORDER BY id',(w.chat,)))
            if i<len(w.history) and w.history[i][0]=='user']
        self.saved = {row[0] for row in w.db.execute(
            'SELECT message FROM bookmarks JOIN messages ON message=id WHERE chat=?',(w.chat,))}
        self.first = 0
        self.active = -1
        self.track()
        self.arrange(w.view.height(),not w.view.isHidden() and not w.kit.files.items)

    def arrange(self,height,visible):
        if not (visible and self.items):
            self.hide()
            self.dismiss()
            return
        length = min(len(self.items),max(1,(height-12)//self.step))
        h = length*self.step
        self.setGeometry(2,112+(height-h)//2,32,h)
        self.first = min(self.first,len(self.items)-length)
        self.show()
        self.raise_()

    def track(self,*_):
        if not self.items:
            return
        view = self.w.view
        bar = view.verticalScrollBar()
        index = len(self.items)-1
        if bar.value()<bar.maximum():
            start = max(0,len(self.w.history)-self.w.count)
            layout = view.document().documentLayout()
            # Binary search only the materialised frames during scrolling.
            pos = bisect_right(view.bubbles,bar.value()+24,
                               key=lambda item:layout.frameBoundingRect(item[0]).top())-1
            index = max(0,bisect_right(self.items,(start+max(0,pos),float('inf')))-1)
        if index!=self.active:
            self.active = index
            length = max(1,self.height()//self.step)
            if not self.first<=index<self.first+length:
                self.first = max(0,index-length//2)
            self.update()

    def paintEvent(self,event):
        with QPainter(self) as p:
            for row,(_,mid) in enumerate(self.items[self.first:self.first+self.height()//self.step]):
                i = row+self.first
                active = i==self.active or i==self.hover
                color = '#c4afff' if mid in self.saved else '#efedf7' if active else '#595861'
                size = 25 if active else 16 if mid in self.saved else 9
                p.fillRect(5,row*self.step+5,size,2,QColor(color))

    def preview(self,y):
        i = self.first+max(0,y)//self.step
        if i==self.hover and self.card.isVisible():
            self.delay.stop()
            return
        if i>=len(self.items):
            return
        self.delay.stop()
        self.hover = i
        idx,mid = self.items[i]
        history = self.w.history
        question = history[idx][1]
        reply = history[idx+1][1] if idx+1<len(history) and history[idx+1][0]=='assistant' else ''
        reply = ' '.join(reply[:800].split())
        for j,label in enumerate(self.lines):
            fm = label.fontMetrics()
            value = ' '.join(question[:500].split()) if j==0 else reply
            line = fm.elidedText(value,Qt.ElideRight,label.width())
            if j==1 and line!=value:
                line = line.removesuffix('…')
                reply = value[len(line):].lstrip()
            else:
                reply = '' if j else reply
            label.setText(line)
        self.pin.setToolTip('Убрать закладку' if mid in self.saved else 'Добавить закладку')
        self.pin.setAccessibleName(self.pin.toolTip())
        icon = QPixmap(16,18)
        icon.fill(Qt.transparent)
        with QPainter(icon) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor('#c8b7fa' if mid in self.saved else '#aeacb5'))
            if mid in self.saved:
                p.setBrush(QColor('#c8b7fa'))
            p.drawPolygon(QPolygon([QPoint(x,y) for x,y in ((3,2),(13,2),(13,16),(8,12),(3,16))]))
        self.pin.setIcon(QIcon(icon))
        top = self.y()+(i-self.first)*self.step-8
        self.card.setGeometry(36,min(top,self.w.view.geometry().bottom()-88),324,86)
        self.card.show()
        self.card.raise_()
        self.update()

    def bookmark(self):
        if self.hover<0:
            return
        mid = self.items[self.hover][1]
        with self.w.db:
            if mid in self.saved:
                self.w.db.execute('DELETE FROM bookmarks WHERE message=?',(mid,))
                self.saved.remove(mid)
            else:
                self.w.db.execute('INSERT OR IGNORE INTO bookmarks VALUES(?)',(mid,))
                self.saved.add(mid)
        self.w.cue('focus')
        y = (self.hover-self.first)*self.step
        self.hover = -1
        self.preview(y)

    def jump(self,index):
        self.dismiss()
        if not 0<=index<len(self.items):
            return
        w = self.w
        idx = self.items[index][0]
        if idx<len(w.history)-w.count:
            w.count = len(w.history)-idx
            w.draw()
        frame = w.view.bubbles[idx-max(0,len(w.history)-w.count)][0]
        rect = w.view.document().documentLayout().frameBoundingRect(frame)
        w.view.verticalScrollBar().setValue(round(rect.top()))
        self.active = index
        self.update()
        w.cue('focus')

    def dismiss(self):
        self.hover = -1
        self.card.hide()
        self.update()

    def eventFilter(self,obj,event):
        if obj is self.card:
            if event.type()==QEvent.Enter:
                self.delay.stop()
            elif event.type()==QEvent.Leave:
                self.delay.start()
            elif event.type()==QEvent.MouseButtonPress and event.button()==Qt.LeftButton:
                self.jump(self.hover)
                return True
        return super().eventFilter(obj,event)

    def leaveEvent(self,event):
        self.delay.start()

    def mouseMoveEvent(self,event):
        self.preview(int(event.position().y()))

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton:
            self.jump(self.first+int(event.position().y())//self.step)

    def wheelEvent(self,event):
        delta = event.angleDelta().y()
        limit = max(0,len(self.items)-self.height()//self.step)
        self.first = min(limit,max(0,self.first+(-3 if delta>0 else 3)))
        self.preview(int(event.position().y()))
