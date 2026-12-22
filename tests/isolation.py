"""Inspect the actual HTTP body sent over the Unix socket, with a real model."""
from pathlib import Path
import tempfile,time,json
import httpx
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QPdfWriter,QPainter
from docx import Document
from luna.ui import Window

app=QApplication([])
app.setQuitOnLastWindowClosed(False)
sent=[]
original=httpx.Client.send

def capture(client,request,*args,**kwargs):
    if request.url.path.endswith('chat/completions'):
        sent.append(json.loads(request.content)['messages'])
    return original(client,request,*args,**kwargs)


def wait():
    start=time.monotonic()
    while w.job:
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-start<100
    app.processEvents()
    assert not w.notice.text(),w.notice.text()


def ask(ids,continuation=False,only=False):
    w.set_files(list(map(str,paths)) if only else [str(paths[i]) for i in ids])
    w.input.setPlainText('Повтори все коды только из TXT.' if only else 'Повтори все коды из вложений без изменений.' if ids else 'Привет! Как тебя зовут?')
    w.send()
    wait()
    answer=w.history[-1][1]
    prompt=json.dumps(sent[-1],ensure_ascii=False)
    print(ids,answer[:250],flush=True)
    for i,marker in enumerate(markers):
        assert (marker in prompt)==(i in ids),prompt
        if i not in ids:
            assert marker not in answer
        else:
            assert marker in answer
    if continuation:
        assert any(row['role']=='assistant' for row in sent[-1])
    if ids:
        assert w.history[-1][2]


with tempfile.TemporaryDirectory() as tmp,patch.object(httpx.Client,'send',capture):
    root=Path(tmp)
    paths=[root/name for name in ('билет.pdf','проект.txt','код.docx')]
    markers=['TRAIN_NUMBER_723723','PROJECT_SECRET_8462','DOCUMENT_CODE_9135']
    pdf=QPdfWriter(str(paths[0]))
    p=QPainter(pdf)
    p.drawText(100,300,markers[0])
    p.end()
    del pdf
    paths[1].write_text(markers[1])
    doc=Document()
    doc.add_paragraph(markers[2])
    doc.save(paths[2])
    w=Window(root)
    w.show()
    try:
        wait()
        for ids in ([0],[1],[0],[0,1],[0,1,2],[1]):
            ask(ids)
        w.close()
        w=Window(root)
        w.show()
        wait()
        ask([1],True)
        ask([1],only=True)
        ask([])
        assert len(sent)==9
    finally:
        w.close()
