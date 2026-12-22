import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtGui import QGuiApplication, QPdfWriter, QPainter, QImage, QFont
from luna.documents import ranked, parts, documents


def make_pdf(path, count=1, scan=False):
    pdf = QPdfWriter(str(path))
    pdf.setResolution(150)
    painter = QPainter(pdf)
    for i in range(count):
        if i:
            pdf.newPage()
        text = 'Северный маяк 7319' if i==count-1 else 'Ежедневный журнал'
        font = QFont('DejaVu Sans',25)
        if scan:
            image = QImage(1100,300,QImage.Format_RGB32)
            image.fill(0xffffffff)
            brush = QPainter(image)
            brush.setFont(font)
            brush.drawText(50,150,text)
            brush.end()
            painter.drawImage(0,0,image)
        else:
            painter.setFont(font)
            painter.drawText(80,150,text)
    painter.end()


class DocumentsPlus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pdf = self.root/'отчёт.pdf'
        self.cache = self.root/'docs.db'

    def test_large(self):
        make_pdf(self.pdf,320)
        states = []
        rows,n = ranked(self.pdf,'Северный маяк',self.cache,progress=states.append)
        self.assertTrue(any('320' in state for state in states))
        self.assertEqual(n,320)
        self.assertEqual(rows[0][0],'стр. 320')
        self.assertIn('7319',rows[0][1])
        before = self.pdf.stat()
        make_pdf(self.pdf,2)
        os.utime(self.pdf,ns=(before.st_atime_ns,before.st_mtime_ns))
        self.assertEqual(ranked(self.pdf,'маяк',self.cache)[1],2)

    @unittest.skipUnless(shutil.which('tesseract') and shutil.which('pdftoppm'),'OCR tools missing')
    def test_scan(self):
        make_pdf(self.pdf,scan=True)
        result = ranked(self.pdf,'маяк',self.cache)
        label,text = result[0][0]
        self.assertIn('OCR',label)
        self.assertIn('маяк',text.lower())
        self.assertIn('7319',text)
        with patch('luna.pdf_reader.recognize',side_effect=AssertionError):
            self.assertEqual(ranked(self.pdf,'маяк',self.cache),result)

    def test_missing_and_cancel(self):
        make_pdf(self.pdf,scan=True)
        with patch('shutil.which',return_value=None),self.assertRaisesRegex(ValueError,'dnf install'):
            ranked(self.pdf,'маяк')
        checks = iter([False,False,True])
        with self.assertRaises(InterruptedError):
            ranked(self.pdf,'маяк',self.cache,lambda:next(checks,True))

    def test_corrupt(self):
        self.pdf.write_bytes(b'%PDF-1.6\nrandom')
        with self.assertRaisesRegex(ValueError,'поврежд'):
            documents([self.pdf],'маяк',self.cache,lambda:False)

    def test_structure(self):
        from docx import Document
        from openpyxl import Workbook
        doc = Document()
        doc.add_paragraph('Смета')
        table = doc.add_table(rows=1,cols=2)
        table.cell(0,0).text = 'Цена'
        table.cell(0,1).text = '375'
        doc.add_paragraph('Конец')
        path = self.root/'file.docx'
        doc.save(path)
        self.assertEqual(list(parts(path)),[('абз. 1','Смета'),('табл. 1, ряд 1','Цена | 375'),('абз. 2','Конец')])
        book = Workbook()
        book.active.append(['первый'])
        sheet = book.create_sheet('Март')
        sheet['B7'] = '=2+2'
        path = self.root/'file.xlsx'
        book.save(path)
        result = list(parts(path))
        self.assertEqual(len(result),2)
        self.assertEqual(result[-1],('Март, ряд 7',' | [B7: формула без результата]'))

    def test_explicit_page(self):
        make_pdf(self.pdf,23)
        rows,n = ranked(self.pdf,'Что написано на странице 12?',self.cache)
        self.assertEqual(n,23)
        self.assertEqual([r[0] for r in rows],['стр. 12'])
        with self.assertRaisesRegex(ValueError,'номеру'):
            ranked(self.pdf,'стр. 25',self.cache)

    def test_resume_ocr(self):
        make_pdf(self.pdf,3,True)
        with patch('luna.pdf_reader.recognize',side_effect=['Первый',InterruptedError]):
            with self.assertRaises(InterruptedError):
                ranked(self.pdf,'стр. 1',self.cache)
        states=[]
        with patch('luna.pdf_reader.recognize',side_effect=['Второй','Третий']) as read:
            self.assertEqual(ranked(self.pdf,'стр. 1',self.cache,progress=states.append)[0][0][1],'Первый')
            self.assertEqual(read.call_count,2)
            self.assertIn('Восстановлена страница 1',states)
        from contextlib import closing
        import sqlite3
        with closing(sqlite3.connect(self.cache)) as db:
            self.assertFalse(db.execute('SELECT * FROM ocr_progress').fetchall())
