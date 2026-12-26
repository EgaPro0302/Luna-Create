import unittest, tempfile
from pathlib import Path
from luna.router import classify
from luna.documents import extract
from luna.storage import database

class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_centroid_cache(self):
        from luna.router import _centroids
        _centroids.cache_clear()
        classify('привет')
        classify('как дела')
        self.assertEqual(_centroids.cache_info().hits,1)

    def test_route(self):
        for mode,phrases in {
            'summary':['дай краткое резюме','перескажи статью'],
            'lookup':['сколько стоит товар','какой срок оплаты','Во сколько состоится встреча команды?'],
            'chat':['привет Луна','объясни код']}.items():
            for phrase in phrases:
                self.assertEqual(classify(phrase),mode)

    def test_history(self):
        db = database(self.folder)
        with db:
            db.execute("INSERT INTO chats VALUES(1,'тест','сегодня')")
            db.execute("INSERT INTO messages VALUES(1,1,'user','привет','')")
        db.close()
        db = database(self.folder)
        self.assertEqual(db.execute('SELECT body FROM messages').fetchone()[0],'привет')
        db.execute('DELETE FROM chats')
        self.assertEqual(db.execute('SELECT COUNT(*) FROM messages').fetchone()[0],0)
        db.close()

    def test_text(self):
        for ext in ('txt','csv','log','md','json'):
            p = self.folder/('demo.'+ext)
            p.write_text('["оплата 550"]' if ext=='json' else 'данные\n'*50+'оплата 550')
            before = p.read_bytes()
            self.assertIn('550',extract(p,'какая оплата')[1])
            self.assertEqual(before,p.read_bytes())
        p.write_text('')
        with self.assertRaises(ValueError):
            extract(p,'тест')

    def test_office(self):
        from docx import Document
        from openpyxl import Workbook
        doc = Document()
        doc.add_paragraph('срок 15 мая')
        p = self.folder/'doc.docx'
        doc.save(p)
        self.assertIn('15 мая',extract(p,'срок')[1])
        book = Workbook()
        book.active.append(['цена',154])
        p = self.folder/'book.xlsx'
        book.save(p)
        self.assertIn('154',extract(p,'цена')[1])

    def test_pdf(self):
        from PySide6.QtGui import QPdfWriter,QPainter,QGuiApplication
        app = QGuiApplication.instance() or QGuiApplication([])
        path = self.folder/'test.pdf'
        pdf = QPdfWriter(str(path))
        painter = QPainter(pdf)
        painter.drawText(100,300,'invoice 137')
        painter.end()
        self.assertIn('137',extract(path,'invoice')[1])
