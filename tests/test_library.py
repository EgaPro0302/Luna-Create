from contextlib import closing
from pathlib import Path
import tempfile
import sqlite3
import unittest
from luna.library import cached,forget
from luna.documents import ranked


class Cache(unittest.TestCase):
    def test_selective_purge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = root/'documents.sqlite3'
            self.assertEqual(cached(cache),[])
            items = [root/name for name in ('a.txt','b.txt','c.md')]
            for i,path in enumerate(items):
                path.write_text(f'Встреча в {i+10} часов')
                ranked(path,'Встреча',cache)
            self.assertEqual(cached(cache),list(map(str,items)))
            for path in (items[0],items[-1]):
                forget(cache,str(path))
                self.assertIn('Встреча',path.read_text())
            self.assertEqual(cached(cache),[str(items[1])])
            with closing(sqlite3.connect(cache)) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM passages').fetchone()[0],1)
                self.assertEqual(db.execute('PRAGMA quick_check').fetchone()[0],'ok')
            self.assertIn('11',ranked(items[1],'Встреча',cache)[0][0][1])
