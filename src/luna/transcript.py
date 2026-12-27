"""One selectable document with independently aligned message frames."""
from PySide6.QtCore import Qt
from PySide6.QtGui import (QColor, QPainter, QPen, QTextCursor,
                           QTextFrameFormat, QTextCharFormat, QTextBlockFormat)
from PySide6.QtWidgets import QTextBrowser, QPushButton


class Transcript(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.bubbles = []
        self.buttons = []
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn)
        self.document().setDocumentMargin(2)

    def loadResource(self,*args):
        return None

    def layout_message(self,frame,left,ideal):
        width = self.viewport().width()-4
        gap = max(width*(.14 if width>620 else .08),width-ideal)
        fmt = frame.frameFormat()
        fmt.setLeftMargin(0 if left else gap)
        fmt.setRightMargin(gap if left else 0)
        frame.setFrameFormat(fmt)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        for args in getattr(self,'bubbles',()):
            self.layout_message(*args)

    def render(self,messages,partial,cards=None):
        for _,button in self.buttons:
            button.hide()
            button.deleteLater()
        self.buttons.clear()
        self.bubbles.clear()
        self.clear()
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        stream = None
        for index,(left,markup,ideal) in enumerate(messages):
            cursor.movePosition(QTextCursor.End)
            spacer = QTextBlockFormat()
            spacer.setLineHeight(14,2)
            cursor.setBlockFormat(spacer)
            fmt = QTextFrameFormat()
            fmt.setPadding(16)
            if cards and index in cards:
                fmt.setBottomMargin(54)
            frame = cursor.insertFrame(fmt)
            args = (frame,left,ideal)
            self.bubbles.append(args)
            self.layout_message(*args)
            if cards and index in cards:
                button = QPushButton('Открыть файл',self.viewport())
                button.setStyleSheet('background:#443555;color:#ebddff;border-radius:7px')
                button.resize(155,34)
                button.clicked.connect(cards[index])
                self.buttons.append((frame,button))
                button.show()
            body = frame.firstCursorPosition()
            body.setBlockFormat(QTextBlockFormat())
            body.insertHtml(markup)
            if markup.endswith('<!--stream-->'):
                body.insertBlock(QTextBlockFormat(),QTextCharFormat())
                body.insertText(partial)
                stream = body
        cursor.endEditBlock()
        return stream

    def paintEvent(self,event):
        paint = QPainter(self.viewport())
        paint.setRenderHint(QPainter.Antialiasing)
        paint.translate(-self.horizontalScrollBar().value(),-self.verticalScrollBar().value())
        layout = self.document().documentLayout()
        for frame,button in self.buttons:
            rect = layout.frameBoundingRect(frame)
            button.move(18,int(rect.bottom())-self.verticalScrollBar().value()-48)
        for frame,left,_ in self.bubbles:
            fmt = frame.frameFormat()
            rect = layout.frameBoundingRect(frame).adjusted(fmt.leftMargin(),0,-fmt.rightMargin(),0)
            if rect.bottom()<self.verticalScrollBar().value():
                continue
            if rect.top()>self.verticalScrollBar().value()+self.viewport().height():
                break
            if left:
                continue
            paint.setBrush(QColor('#2b2935'))
            paint.setPen(QPen(QColor('#3c394a'),1))
            paint.drawRoundedRect(rect.adjusted(.5,.5,-.5,-.5),8,8)
        paint.end()
        super().paintEvent(event)
        if trace:=getattr(self,'paint_trace',None):
            from time import perf_counter
            trace.last_paint=perf_counter()-trace.start
            if trace.first_paint is None:
                trace.first_paint=trace.last_paint
            if after:=getattr(self,'after_paint',None):
                from PySide6.QtCore import QTimer
                self.after_paint=self.paint_trace=None
                callback,summary,folder=after
                QTimer.singleShot(0,lambda:callback(summary,folder,trace))
