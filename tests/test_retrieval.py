from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from luna.documents import ranked, segments
from luna.finder import matches


class Retrieval(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.cache=self.root/'documents.sqlite3'

    def test_exact_line_and_repair(self):
        path=self.root/'a.txt'
        path.write_text('aaa\nbbb\nccc')
        for _ in range(2):
            self.assertEqual(ranked(path,'Что в строке 2?',self.cache)[0],[('строка 2','bbb')])
            with closing(sqlite3.connect(self.cache)) as db,db:
                db.execute('DELETE FROM passages')

    def test_structural(self):
        p='Фраза завершена. '*22
        chunks=list(segments(p+'\n\n'+'Продолжение главы. '*21))
        self.assertEqual(chunks[0],p.strip())
        self.assertTrue(chunks[1].startswith('Продолжение'))

    def test_cached_json(self):
        path=self.root/'a.md'
        path.write_text('Код X33')
        ranked(path,'Код',self.cache)
        with closing(sqlite3.connect(self.cache)) as db,db:
            db.execute("UPDATE docs SET chunks='{'")
        self.assertEqual(ranked(path,'Код',self.cache)[0][0][1],'Код X33')

    def test_stale_search(self):
        for suffix in ('md','txt'):
            path=self.root/('b.'+suffix)
            path.write_text('Сигнал1234')
            ranked(path,'Код',self.cache)
            def hits():
                return list(matches(self.root,'A','','сигнал1234',lambda:False))
            self.assertEqual(len(hits()),1)
            path.write_text('Сигнал9876')
            self.assertFalse(hits())
            path.unlink()
            self.assertFalse(hits())
