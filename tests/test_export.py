import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtGui import QGuiApplication
from pypdf import PdfReader
from luna.export import export


class Export(unittest.TestCase):
    def test_formats(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'чат.md'
            rows = [('user','Вопрос',''),('assistant','Ответ 9876','книга.pdf · стр. 7')]*40
            export(path,'Маршрут',rows)
            self.assertEqual(path.read_text().count('книга.pdf'),40)
            path = path.with_suffix('.pdf')
            export(path,'Маршрут',rows)
            pdf = PdfReader(path)
            self.assertGreater(len(pdf.pages),1)
            text = ''.join(p.extract_text() for p in pdf.pages)
            self.assertEqual(text.count('9876'),40)
            self.assertIn('книга.pdf',text)
            original = path.read_bytes()
            with patch('luna.export.pdf',side_effect=ValueError),self.assertRaises(ValueError):
                export(path,'Ошибка',rows)
            self.assertEqual(original,path.read_bytes())
