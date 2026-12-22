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

# Open a retained citation via the same anchor handler as the transcript.
import json
from unittest.mock import patch
from PySide6.QtCore import QUrl,QTimer
from luna.ui import Window
from luna.provenance import revision
with tempfile.TemporaryDirectory() as tmp,patch.object(Window,'start'):
    root=Path(tmp)
    path=root/'multi.pdf'
    make_pdf(path,6)
    window=Window(root)
    window.show()
    meta={'files':revision([path]),'paths':[str(path)],'extracts':[[0,'стр. 6','Северный маяк 7319']]}
    with window.db:
        key=window.db.execute("INSERT INTO messages VALUES(NULL,?,'assistant','Ответ','multi.pdf')",(window.chat,)).lastrowid
        window.db.execute('INSERT INTO evidence VALUES(?,?)',(key,json.dumps(meta)))
    window.reload(window.chat)
    visited=[]
    def check():
        view=app.activeModalWidget()
        if isinstance(view,Viewer) and view.job:
            QTimer.singleShot(25,check)
            return
        if isinstance(view,Viewer):
            visited.append((view.number.value(),view.text.toPlainText()))
        if view:
            view.reject()
    QTimer.singleShot(60,check)
    window.view.anchorClicked.emit(QUrl('source:0'))
    assert visited[0][0]==6 and '7319' in visited[0][1]
    window.close()
    print('Citation click OK')
