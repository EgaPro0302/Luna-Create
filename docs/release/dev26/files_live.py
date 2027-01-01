from tempfile import TemporaryDirectory
from pathlib import Path
from types import SimpleNamespace
from time import perf_counter
from PySide6.QtGui import QGuiApplication,QImage,QPainter,QFont
from luna.access import Access
from luna.files26 import handle
app=QGuiApplication([])
with TemporaryDirectory() as d:
    p=Path(d)/'data'
    p.mkdir()
    access=Access(d)
    access.grant(p)
    e=SimpleNamespace(tool_root=str(p),access=access,desktop=None,approve=None)
    def ask(t):
        start=perf_counter()
        print(t,handle(e,t,{},lambda:False,lambda *_:None).replace(str(p),'[root]'),e.outcome,round(perf_counter()-start,3))
    (p/'План.txt').write_text('Поезда следуют в столицу каждый вторник.')
    (p/'Иное.txt').write_text('Зебры питаются травой и листьями.')
    ask('Найди файлы по смыслу расписание поездов')
    for f in p.iterdir():
        f.unlink()
    image=QImage(900,200,QImage.Format_ARGB32)
    image.fill(0xffffffff)
    pen=QPainter(image)
    pen.setFont(QFont('DejaVu Sans',36))
    pen.drawText(65,100,'Код ошибки 504')
    pen.end()
    image.save(str(p/'Пример.png'))
    ask('Найди файлы с надписью Код ошибки')
