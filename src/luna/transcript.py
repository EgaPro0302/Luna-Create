"""One selectable document with independently aligned message frames."""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import (QColor, QLinearGradient, QPainter, QPen, QTextCursor,
                           QTextFrameFormat, QTextCharFormat, QTextBlockFormat)
from PySide6.QtWidgets import QTextBrowser


class Transcript(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.bubbles = []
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

    def render(self,messages,partial):
        self.bubbles.clear()
        self.clear()
        cursor = QTextCursor(self.document())
        cursor.beginEditBlock()
        stream = None
        for left,markup,ideal in messages:
            cursor.movePosition(QTextCursor.End)
            spacer = QTextBlockFormat()
            spacer.setLineHeight(14,2)
            cursor.setBlockFormat(spacer)
            fmt = QTextFrameFormat()
            fmt.setPadding(16)
            frame = cursor.insertFrame(fmt)
            args = (frame,left,ideal)
            self.bubbles.append(args)
            self.layout_message(*args)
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
        for frame,left,_ in self.bubbles:
            fmt = frame.frameFormat()
            rect = layout.frameBoundingRect(frame).adjusted(fmt.leftMargin(),0,-fmt.rightMargin(),0)
            if rect.bottom()<self.verticalScrollBar().value():
                continue
            if rect.top()>self.verticalScrollBar().value()+self.viewport().height():
                break
            fill = QLinearGradient(rect.topLeft(),rect.bottomRight())
            fill.setColorAt(0,QColor('#302b40' if left else '#443063'))
            fill.setColorAt(1,QColor('#242131' if left else '#302344'))
            paint.setBrush(fill)
            paint.setPen(QPen(QColor('#494159' if left else '#725398'),1))
            paint.drawRoundedRect(rect.adjusted(.5,.5,-.5,-.5),19,19)
        paint.end()
        super().paintEvent(event)
