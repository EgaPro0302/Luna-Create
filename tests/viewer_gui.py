import tempfile,time
from pathlib import Path
from PySide6.QtWidgets import QApplication,QWidget
from luna.viewer import Viewer
from test_documents_plus import make_pdf

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
def wait():
    start=time.monotonic()
    while dialog.job:
        app.processEvents()
        time.sleep(.005)
        assert time.monotonic()-start<40
    app.processEvents()


with tempfile.TemporaryDirectory() as tmp:
    parent=QWidget()
    parent.folder=Path(tmp)
    path=Path(tmp)/'book.pdf'
    for scan in (False,True):
        make_pdf(path,4,scan)
        dialog=Viewer(parent,path,2)
        dialog.show()
        wait()
        assert dialog.number.value()==2 and not dialog.pages.item(1).icon().isNull()
        dialog.query.setText('7319')
        dialog.find()
        wait()
        print(scan,dialog.number.value(),dialog.text.toPlainText(),dialog.status.text())
        assert dialog.number.value()==4 and dialog.text.textCursor().selectedText()=='7319'
        dialog.reject()
