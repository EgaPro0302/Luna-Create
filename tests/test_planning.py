from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from luna.config import MODEL,LARGER_MODEL
from luna.core import analyze,context,route,verify,missing_ids
from luna.storage import database
from luna.memory import remember, facts
from luna.backups import restore


class Planning(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_follow(self):
        paths = ['a.txt','b.pdf']
        history = [('assistant','ABC','source',{'paths':paths[:1]})]
        self.assertEqual(analyze('Продолжи',paths,history).paths,('a.txt',))
        self.assertEqual(analyze('Сравни документы',paths,history).paths,tuple(paths))
        self.assertEqual(analyze('Привет',paths,history).paths,())
        self.assertFalse(analyze('Продолжи',paths,history,'Без файлов').paths)
        self.assertEqual(analyze('Привет',paths,history,'Все файлы').paths,tuple(paths))
        self.assertTrue(analyze('Новая тема',paths,history).reset)

    def test_auto(self):
        with patch('luna.core.available_models',return_value=[MODEL,LARGER_MODEL]),patch.object(
                Path,'read_text',return_value='MemAvailable: 6000000 kB'):
            self.assertEqual(route(analyze('Обоснуй',[],[]),'Авто',MODEL),LARGER_MODEL)
            self.assertEqual(route(analyze('Привет',[],[]),'Авто',LARGER_MODEL),MODEL)

    def test_auto_warm(self):
        from luna.qwen35 import PROFILE
        from luna.config import public_name
        names = [MODEL,LARGER_MODEL,PROFILE]
        self.assertEqual(list(map(public_name,names)),['Luna Lite','Luna Medium','Luna Max'])
        with patch('luna.core.available_models',return_value=names), patch('luna.resources.memory') as ram:
            ram.return_value = {'MemAvailable':8*1024**3}
            self.assertEqual(route(analyze('Привет',[],[]),'Авто',LARGER_MODEL,LARGER_MODEL),LARGER_MODEL)
            self.assertEqual(route(analyze('Обоснуй',[],[]),'Авто',MODEL,MODEL),PROFILE)
            self.assertEqual(route(analyze('Сравни 3 и 5',[],[]),'Авто',MODEL,MODEL),LARGER_MODEL)
            self.assertEqual(route(analyze('Как дела?',[],[]),'Авто',MODEL,LARGER_MODEL),MODEL)
            ram.return_value = {'MemAvailable':2*1024**3}
            self.assertEqual(route(analyze('Обоснуй',[],[]),'Авто',MODEL,PROFILE),MODEL)

    def test_checks(self):
        meta = dict(paths=['a.pdf','b.txt'],extracts=[[0,'стр. 1','Цена: 10'],[1,'строка 2','Цена: 20']])
        for word in ('цитата','страница','источник','значения'):
            self.assertIn(word,verify('«Выдуманная фраза», c.pdf стр. 32',meta))
        self.assertEqual(missing_ids('Код ABC777?', [('a.pdf',[('стр. 1','ABC778')],1)]),['abc777'])

    def test_schema_history(self):
        with closing(database(self.root)) as db,db:
            db.execute("INSERT INTO facts(category,body) VALUES('Обо мне','Меня зовут Лев')")
            db.execute('PRAGMA user_version=2')
        with closing(database(self.root)) as db,db:
            remember(db,'Меня зовут Пётр',7)
            self.assertEqual(len(facts(db)),1)
            self.assertEqual(db.execute('SELECT count(*) FROM fact_log').fetchone()[0],2)
            db.execute('DELETE FROM facts')
            self.assertFalse(db.execute('SELECT * FROM fact_log').fetchall())
        restore(self.root,next((self.root/'backups').glob('*before-schema-3*')))
        with closing(database(self.root)) as db:
            self.assertIn('Лев',facts(db)[0][-1])

    def test_control(self):
        with closing(database(self.root)) as db,db:
            remember(db,'Проект ТАЙНА777')
            db.execute("INSERT INTO materials VALUES(1,'Заметка','ТАЙНА777','Запуск', '',0)")
        q = 'ТАЙНА777'
        args = self.root,analyze(q,[],[]),[],{},q,1,False
        self.assertEqual(len(context(*args)[1]),2)
        self.assertEqual(context(*args,False,False)[1],[])

    def test_conflict(self):
        from luna.memory import save
        with closing(database(self.root)) as db:
            remember(db,'Меня зовут Павел')
            with self.assertRaises(ValueError):
                save(db,'Обо мне','Меня зовут Жан')
            self.assertEqual(len(facts(db)),1)

    def test_bad_snapshot(self):
        import sqlite3
        from luna.backups import backup
        with closing(database(self.root)) as db,db:
            remember(db,'Меня зовут Егор')
        copy=backup(self.root)
        self.assertEqual(copy.stat().st_mode & 0o777,0o600)
        with closing(sqlite3.connect(copy)) as db,db:
            db.execute('DROP TABLE revisions')
        with self.assertRaises(sqlite3.DatabaseError):
            restore(self.root,copy)
        with closing(database(self.root)) as db:
            self.assertEqual(len(facts(db)),1)
