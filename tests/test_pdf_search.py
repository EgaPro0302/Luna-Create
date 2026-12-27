from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from PySide6.QtGui import QGuiApplication,QPainter,QImage,QPdfWriter,QFont
from benchmarks.desktop_p0 import Engine,setup,ask

QUESTION = 'У меня на рабочем столе лежал PDF про билеты. Найди и расскажи, что там было'


def page(path,text,scan=False):
    pdf = QPdfWriter(str(path))
    pdf.setResolution(150)
    painter = QPainter(pdf)
    painter.drawText(100,150,'Обложка')
    pdf.newPage()
    if scan:
        image = QImage(1100,300,QImage.Format_RGB32)
        image.fill('white')
        brush = QPainter(image)
    else:
        brush = painter
    brush.setFont(QFont('DejaVu Sans',23))
    brush.drawText(40,140,text)
    if scan:
        brush.end()
        painter.drawImage(0,0,image)
    painter.end()


class PdfSearch(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'Desktop'
        self.root.mkdir()
        self.e = Engine(self.root.parent)
        self.addCleanup(self.e.close)
        setup(self.e,self.root)
        page(self.root/'a.pdf','Билеты на поезд до Казани')

    @patch('luna.web.fetch',side_effect=AssertionError)
    def test_find(self,web):
        with self.assertRaises(ValueError):
            ask(self.e,QUESTION)
        self.e.access.grant(self.root,['list','read'])
        page(self.root/'билеты.pdf','Сегодня выходной')
        result = ask(self.e,QUESTION)[0]
        self.assertIn('a.pdf',result)
        self.assertIn('стр. 2',result)
        self.assertIn('Казани',result)
        self.assertNotIn('билеты.pdf',result)
        page(self.root/'b.pdf','Экзаменационные билеты по биологии',True)
        result = ask(self.e,QUESTION)[0]
        self.assertIn('несколько',result)
        self.assertIn('b.pdf',result)
        self.assertIn('OCR',result)
        self.assertIn('биологии',result)
        self.assertFalse(self.e.receipts)
        with self.assertRaises(InterruptedError):
            ask(self.e,QUESTION,cancel=lambda:True)

    def test_ticket(self):
        page(self.root/'a.pdf','Билет №3. Фотосинтез PRIVATE747')
        self.e.access.grant(self.root)
        self.e.approve.return_value=True
        q='Найди в разрешённой папке PDF с билетами, объясни третий билет, подбери публичные источники по теме и сохрани краткий ответ в новый TXT'
        with patch('luna.web.fetch') as network:
            result=ask(self.e,q)[0]
            self.assertIn('стр. 2',result)
            network.assert_not_called()
            with self.assertRaises(ValueError):
                ask(self.e,'Публичная тема: фотосинтез',2)
            network.side_effect=[{'search':[{'title':'Свет','pageid':51}]},
                                 {'pages':[{'pageid':51,'extract':'Энергия света используется для синтеза органических веществ.'}]}]
            answer=ask(self.e,'Публичная тема: фотосинтез')[0]
            self.assertIn('Сохранено и проверено',answer)
            self.assertNotIn('PRIVATE747',repr(network.call_args_list))
            self.assertIn('Энергия света',(self.root/'Билет-3.txt').read_text())
            self.assertIn('PRIVATE747',(self.root/'Билет-3.txt').read_text())

    def test_scoped_question(self):
        q='Найди PDF про билеты и расскажи, что там'
        self.assertIn('уточни',ask(self.e,q)[0])
        self.assertEqual(self.e.outcome,'waiting')
        self.e.access.grant(self.root,['list','read'])
        result=ask(self.e,q)[0]
        self.assertIn('Казани',result)
        self.assertIn('стр. 2',result)
        page(self.root/'train.pdf','Билеты на поезд')
        self.assertIn('несколько',ask(self.e,q)[0])
        self.assertEqual(self.e.outcome,'waiting')
