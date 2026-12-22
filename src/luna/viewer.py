"""One raster at a time. Searchable text and OCR are shared with the library."""
import re
import tempfile
from pathlib import Path
from PySide6.QtCore import QThread,Signal,Qt,QSize
from PySide6.QtGui import QPixmap,QIcon,QTextCursor
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,
    QListWidget,QListWidgetItem,QScrollArea,QPlainTextEdit,QSpinBox,QSplitter)
from pypdf import PdfReader
from .pdf_reader import run
from .documents import indexed


class Render(QThread):
    image = Signal(int,bytes)
    count = Signal(int)
    state = Signal(str)

    def __init__(self,parent,number):
        super().__init__(parent)
        self.path,self.cache,self.number = parent.path,parent.cache,number
        self.load = parent.rows is None
        self.rows = None
        self.error = ''

    def run(self):
        stop = self.isInterruptionRequested
        try:
            with self.path.open('rb') as stream:
                n = len(PdfReader(stream).pages)
            self.count.emit(n)
            with tempfile.TemporaryDirectory() as tmp:
                base = str(Path(tmp)/'page')
                for i in [self.number]+[v for v in range(max(1,self.number-2),min(n,self.number+3)+1) if v!=self.number]:
                    if stop():
                        return
                    run(['pdftoppm','-f',str(i),'-l',str(i),'-singlefile','-scale-to',
                         '1450' if i==self.number else '128','-png',str(self.path),base],stop)
                    self.image.emit(i,Path(base+'.png').read_bytes())
            if self.load:
                self.rows = indexed(self.path,self.cache,stop,self.state.emit)
        except InterruptedError:
            self.error = 'Обработка остановлена'
        except Exception as exc:
            self.error = 'Ошибка PDF · '+str(exc)


class Viewer(QDialog):
    def __init__(self,parent,path,page=1,excerpt=''):
        super().__init__(parent)
        self.setWindowTitle('Luna · '+Path(path).name)
        self.resize(1040,740)
        self.path = Path(path).resolve()
        self.cache = parent.folder/'documents.sqlite3'
        self.rows = self.job = self.pending = None
        self.closing = False
        box = QVBoxLayout(self)
        bar = QHBoxLayout()
        box.addLayout(bar)
        bar.addWidget(QLabel('Страница'))
        self.number = QSpinBox()
        self.number.setRange(1,1000000)
        self.number.setValue(page)
        self.number.setKeyboardTracking(False)
        bar.addWidget(self.number)
        self.total = QLabel()
        bar.addWidget(self.total)
        self.query = QLineEdit(placeholderText='Найти в документе…')
        bar.addWidget(self.query,1)
        self.query.returnPressed.connect(self.find)
        for title,slot in [('Далее',self.find),('Стоп',self.stop),('Закрыть',self.reject)]:
            btn=QPushButton(title)
            btn.setAutoDefault(False)
            btn.clicked.connect(slot)
            bar.addWidget(btn)
        split = QSplitter()
        box.addWidget(split,1)
        self.pages = QListWidget()
        self.pages.setIconSize(QSize(76,99))
        self.pages.setMaximumWidth(155)
        split.addWidget(self.pages)
        area = QScrollArea()
        self.image = QLabel()
        area.setWidget(self.image)
        self.area = area
        split.addWidget(area)
        self.text = QPlainTextEdit(readOnly=True)
        self.text.setPlainText(excerpt)
        split.addWidget(self.text)
        split.setSizes([140,550,300])
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        box.addWidget(self.status)
        self.number.valueChanged.connect(self.go)
        self.pages.currentRowChanged.connect(lambda i:self.number.setValue(i+1) if i>=0 else None)
        self.go(page)

    def populate(self,n):
        if not self.pages.count():
            self.total.setText(f'из {n}')
            self.number.setMaximum(n)
            self.pages.addItems([str(i+1) for i in range(n)])
            self.pages.setCurrentRow(self.number.value()-1)

    def show_image(self,i,data):
        pic = QPixmap()
        pic.loadFromData(data)
        item = self.pages.item(i-1)
        if item:
            item.setIcon(QIcon(pic.scaledToWidth(72,Qt.SmoothTransformation)))
        if i==self.number.value():
            self.original = pic
            self.fit()

    def fit(self):
        if hasattr(self,'original'):
            pic=self.original.scaledToWidth(max(240,self.area.viewport().width()-16),Qt.SmoothTransformation)
            self.image.setPixmap(pic)
            self.image.resize(pic.size())

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fit()

    def go(self,i):
        if self.job:
            self.pending = i
            self.job.requestInterruption()
            return
        self.pages.setCurrentRow(i-1)
        self.image.clear()
        if hasattr(self,'original'):
            del self.original
        self.status.setText('Читаю страницу…')
        self.job = Render(self,i)
        self.job.count.connect(self.populate)
        self.job.image.connect(self.show_image)
        self.job.state.connect(self.status.setText)
        self.job.finished.connect(self.ready)
        self.job.start()

    def ready(self):
        job,self.job = self.job,None
        job.deleteLater()
        if self.closing:
            super().reject()
            return
        if self.pending:
            page,self.pending = self.pending,None
            self.go(page)
            return
        if job.rows is not None:
            self.rows = {}
            for label,body in job.rows:
                self.rows.setdefault(int(label.split()[1]),[]).append(body)
        self.status.setText(job.error or 'Выдели текст справа и нажми Ctrl+C для копирования')
        if self.rows is not None:
            self.text.setPlainText('\n'.join(self.rows.get(job.number,[])))
            if not self.text.toPlainText():
                self.status.setText('На странице нет распознанного текста.')
            if self.query.text():
                self.text.find(self.query.text())

    def find(self):
        term = self.query.text()
        if not term or not self.rows or self.job:
            return
        if self.text.find(term):
            return
        for offset in range(1,self.pages.count()+1):
            page = (self.number.value()-1+offset)%self.pages.count()+1
            if term.casefold() in '\n'.join(self.rows.get(page,[])).casefold():
                if page==self.number.value():
                    self.text.moveCursor(QTextCursor.Start)
                    self.text.find(term)
                else:
                    self.number.setValue(page)
                return
        self.status.setText('Совпадений нет')

    def stop(self):
        self.pending = None
        if self.job:
            self.job.requestInterruption()

    def reject(self):
        if self.job:
            self.closing = True
            self.stop()
        else:
            super().reject()
