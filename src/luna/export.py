"""Export a snapshot of the conversation. Never dereference embedded URLs."""
from pathlib import Path
from PySide6.QtCore import QIODevice, QSaveFile, QThread, QMarginsF
from PySide6.QtGui import QPdfWriter, QTextDocument, QTextCursor, QTextCharFormat, QColor, QFont


def markdown(title, rows):
    yield '# '+title+'\n\n'
    for role,body,source in rows:
        yield ('## Ты' if role=='user' else '## Luna')+'\n\n'
        yield body+'\n\n'
        if source:
            yield '> '+source.replace('\n','\n> ')+'\n\n'


def pdf(device,title,rows):
    writer = QPdfWriter(device)
    writer.setTitle(title)
    writer.setResolution(96)
    writer.setPageMargins(QMarginsF(18,18,18,18))
    document = QTextDocument()
    document.setDefaultFont(QFont('Noto Sans',11))
    cursor = QTextCursor(document)

    def line(text,size,color,bold=False):
        fmt = QTextCharFormat()
        fmt.setFontPointSize(size)
        fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Bold)
        cursor.insertText(text+'\n',fmt)

    line(title,18,'#211736',True)
    for role,body,source in rows:
        line('\n'+('Ты' if role=='user' else 'Luna'),12,'#69429e',True)
        line(body,11,'#211736')
        if source:
            line(source,9,'#675d72')
    document.print_(writer)


def export(path,title,rows):
    device = QSaveFile(str(path))
    if not device.open(QIODevice.WriteOnly):
        raise OSError(device.errorString())
    try:
        if Path(path).suffix.lower()=='.pdf':
            pdf(device,title,rows)
        else:
            for part in markdown(title,rows):
                data = part.encode()
                if device.write(data)!=len(data):
                    raise OSError(device.errorString())
        if device.pos()<=0 or not device.commit():
            raise OSError(device.errorString())
    except Exception:
        device.cancelWriting()
        raise


class ExportJob(QThread):
    error = ''
    def __init__(self,parent,path,title,rows):
        super().__init__(parent)
        self.args = path,title,list(rows)

    def run(self):
        try:
            export(*self.args)
        except Exception as exc:
            self.error = str(exc)
