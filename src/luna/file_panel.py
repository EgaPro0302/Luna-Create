"""Read-only, ephemeral file cards. Stored chat text never authorizes preview."""
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QObject,Qt,Signal,QThreadPool,QProcess,QSize,QRectF
from PySide6.QtGui import QColor,QFont,QShortcut,QPainter,QTextCursor,QTextBlockFormat
from PySide6.QtWidgets import (QFrame,QListWidget,QListWidgetItem,QStyledItemDelegate,
                               QStyle,QLabel,QTextEdit)
from .kit import button,text,pix
from .cards import checked,preview_text,open_document


def kind(item):
    ext = Path(item.path).suffix.lower()
    return {'.zip':'ZIP-архив','.txt':'Текстовый документ','.md':'Markdown'}.get(ext,ext[1:].upper() or 'Файл')


class FileDelegate(QStyledItemDelegate):
    def paint(self,p,o,index):
        item = index.data(Qt.UserRole)
        p.save()
        p.translate(o.rect.topLeft())
        width = o.rect.width()
        p.setRenderHint(QPainter.Antialiasing)
        if o.state & (QStyle.State_Selected|QStyle.State_MouseOver):
            p.fillRect(0,0,width,74,QColor('#292736'))
        if index.row():
            p.fillRect(0,0,width,1,QColor('#2d2f37'))
        archive = kind(item)=='ZIP-архив'
        p.setPen(Qt.NoPen)
        p.setBrush(QColor('#382e25' if archive else '#2c293a'))
        p.drawRoundedRect(QRectF(21,16,38,42),9,9)
        p.drawPixmap(29,26,pix('zip' if archive else 'file',22,'#ebc387' if archive else '#bab0fb'))
        f = QFont('Inter')
        f.setPixelSize(17)
        p.setFont(f)
        p.setPen(QColor('#f2f2f5'))
        p.drawText(74,32,p.fontMetrics().elidedText(item.display_name,Qt.ElideMiddle,width-222))
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(QColor('#989ba7'))
        p.drawText(74,54,kind(item))
        f.setPixelSize(14)
        p.setFont(f)
        try:
            stamp = datetime.fromtimestamp(item.revision[3]/1e9).strftime('%H:%M')
        except (ValueError,OverflowError,OSError):
            stamp = '—'
        p.drawText(width-87,43,stamp)
        p.drawPixmap(width-39,29,pix('next',16))
        p.restore()


class Results(QObject):
    loaded = Signal(int,object,str,str)

    def __init__(self,shell):
        super().__init__(shell)
        self.s = shell
        self.w = w = shell.w
        self.nonce = 0
        self.items = ()
        self.chosen = None
        self.loaded.connect(self.finish)
        self.thread = root = QFrame(shell.body,objectName='fileThread')
        root.hide()
        self.ask = text(root,'',18,'#f0ecfc')
        self.ask.setStyleSheet(self.ask.styleSheet()+';background:#292735;border:1px solid #393648;border-radius:20px;border-bottom-right-radius:5px;padding:0 21px;letter-spacing:-.24px')
        self.logo = QLabel(root)
        self.logo.setPixmap(pix('logo',35))
        self.brand = text(root,'Luna',19,bold=True)
        self.answer = text(root,'',19)
        self.answer.setStyleSheet(self.answer.styleSheet()+';letter-spacing:-.24px')
        for field in (self.ask,self.answer):
            field.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.rows = QListWidget(root,objectName='fileRows')
        self.rows.setItemDelegate(FileDelegate(self.rows))
        self.rows.setMouseTracking(True)
        self.rows.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.rows.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.rows.itemClicked.connect(self.select)
        self.rows.itemActivated.connect(self.select)
        self.caption = button(root,'   Рабочий стол    ·    По дате изменения',self.original,'folder','fileNote')
        self.caption.setToolTip('Показать весь диалог')
        self.copy = button(root,'',w.copy_last,'copy')
        self.retry = button(root,'',self.repeat,'retry')
        self.panel = panel = QFrame(shell.body,objectName='previewKit')
        panel.hide()
        self.head = text(panel,'Просмотр файла',20,bold=True)
        self.head.setGeometry(26,0,330,84)
        self.close_btn = button(panel,'',lambda:self.close(True),'x',size=21,color='#eeeef4')
        self.close_btn.setGeometry(373,25,33,33)
        self.close_btn.setAccessibleName('Закрыть просмотр')
        self.path = text(panel,'',13,'#989ba7')
        self.path.setGeometry(56,84,346,23)
        folder = QLabel(panel)
        folder.setPixmap(pix('folder',20))
        folder.setGeometry(26,84,20,22)
        self.paper = QFrame(panel,objectName='paper')
        icon = QLabel(self.paper)
        icon.setPixmap(pix('file',22,'#bab0fb'))
        icon.setAlignment(Qt.AlignCenter)
        icon.setStyleSheet('background:#2c293a;border-radius:9px')
        icon.setGeometry(23,26,38,42)
        self.name = text(self.paper,'',17)
        self.name.setGeometry(72,24,278,24)
        self.kind = text(self.paper,'',13,'#989ba7')
        self.kind.setGeometry(72,50,280,21)
        self.body = QTextEdit(self.paper,readOnly=True)
        self.body.setStyleSheet('padding:0;border:none;background:transparent;color:#dbdce3;font:16px Inter')
        self.body.document().setDocumentMargin(0)
        self.meta = text(panel,'',13,'#989ba7')
        self.mode = text(panel,'Только чтение',13,'#989ba7')
        self.kate = Path('/usr/bin/kate').is_file()
        self.open = button(panel,' Открыть в Kate' if self.kate else ' Открыть в приложении',
                           self.launch,'open','openKit',19,'#211c34')
        QShortcut('Esc',w,activated=self.close)

    def layout(self,x,width,y,h,W):
        q = self.s.preview
        self.panel.setVisible(q>0)
        self.panel.setGeometry(round(W-432*q),74,432,h-74)
        height = min(419,h-360)
        self.paper.setGeometry(27,128,379,height)
        self.body.setGeometry(23,90,333,height-104)
        self.meta.setGeometry(26,146+height,240,24)
        self.mode.setGeometry(310,146+height,99,24)
        self.open.setGeometry(27,194+height,379,48)
        if not self.items:
            return
        w = self.w
        w.copy.hide()
        w.view.hide()
        self.thread.setGeometry(round(x),74+round(14*(1-self.s.results)),round(width),round(y-80))
        compact = y<660
        top = 12 if compact else 62
        box = min(width,self.ask.fontMetrics().horizontalAdvance(self.question)+46)
        self.ask.setText(self.ask.fontMetrics().elidedText(self.question,Qt.ElideRight,round(box-44)))
        self.ask.setGeometry(round(width-box),top,round(box),63)
        offset = 86 if compact else 169
        self.logo.setGeometry(0,offset,35,35)
        self.brand.setGeometry(44,offset,100,35)
        self.answer.setGeometry(0,offset+46,round(width),34)
        start = offset+103
        size = min(len(self.items)*74+2,max(76,round(y-74-start-63)))
        self.rows.setGeometry(0,start,round(width),size)
        self.caption.setGeometry(0,start+size+12,310,35)
        self.copy.setGeometry(round(width)-71,start+size+12,34,35)
        self.retry.setGeometry(round(width)-34,start+size+12,34,35)

    def show(self,question,items):
        self.question = question
        self.ask.setToolTip(question)
        self.items = items
        self.rows.clear()
        for item in items:
            row = QListWidgetItem(item.display_name,self.rows)
            row.setToolTip(item.display_name)
            row.setData(Qt.UserRole,item)
            row.setSizeHint(QSize(0,74))
        self.rows.setCurrentRow(-1)
        self.answer.setText('Вот три файла, которые менялись последними.' if len(items)==3 else
                            f'По дате изменения · файлов {len(items)}')
        self.thread.show()
        self.s.results = 0.
        self.s.transition('results',1.,.48)

    def clear(self):
        self.items = ()
        self.rows.clear()
        self.thread.hide()
        self.close()

    def original(self):
        self.clear()
        self.w.draw()

    def repeat(self):
        if not self.w.job and not self.w.input.toPlainText():
            self.w.input.setPlainText(self.question)
            self.w.send()
        else:
            self.w.notice.setText('Сохрани черновик перед повтором.')

    def close(self,clicked=False):
        self.nonce += 1
        if self.chosen:
            self.chosen = None
            if clicked:
                self.w.cue('close')
            self.s.transition('preview',0,.6)
            self.rows.clearSelection()
            self.rows.setFocus()

    def select(self,row):
        item = row.data(Qt.UserRole)
        if self.chosen==item:
            return
        self.nonce += 1
        nonce = self.nonce
        self.chosen = item
        self.w.cue('open')
        self.open.setEnabled(False)
        self.body.setPlainText('Чтение…')
        self.meta.clear()
        self.path.setText('Рабочий стол   /   '+self.path.fontMetrics().elidedText(item.display_name,Qt.ElideMiddle,205))
        self.name.setText(self.name.fontMetrics().elidedText(item.display_name,Qt.ElideMiddle,277))
        self.name.setToolTip(item.display_name)
        self.kind.setText(kind(item))
        self.s.transition('preview',1,.64)
        self.panel.raise_()
        def load():
            try:
                data = preview_text(self.w.engine,item)
                error = ''
            except (ValueError,OSError) as exc:
                data,error = '',str(exc)
            if self.nonce==nonce:
                self.loaded.emit(nonce,item,data,error)
        QThreadPool.globalInstance().start(load)

    def finish(self,nonce,item,data,error):
        if nonce!=self.nonce or item!=self.chosen:
            return
        if not self.w.engine.access.allows(item.root,'read_file'):
            error = 'Нет разрешения на чтение.'
        self.body.setPlainText(error or data)
        cursor = self.body.textCursor()
        cursor.select(QTextCursor.Document)
        fmt = QTextBlockFormat()
        fmt.setLineHeight(32,QTextBlockFormat.FixedHeight.value)
        cursor.mergeBlockFormat(fmt)
        count = sum(bool(line.strip()) for line in data.splitlines())
        self.meta.setText('' if error else f'{count} строк · UTF-8')
        self.open.setEnabled(not error)

    def launch(self):
        if not self.chosen:
            return
        try:
            if self.kate:
                checked(self.w.engine,self.chosen,True)
                if self.w.engine.access.decision('control','kate',consume=True) is False:
                    raise ValueError('Открытие в Kate запрещено в матрице прав.')
                ok,_ = QProcess.startDetached('/usr/bin/kate',[str(self.chosen.trusted_path)])
                if not ok:
                    raise ValueError('Не удалось запустить Kate.')
            else:
                open_document(self.w.engine,self.chosen)
        except (ValueError,OSError) as exc:
            self.body.setPlainText(str(exc))
            self.open.setEnabled(False)
