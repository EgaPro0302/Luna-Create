import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from luna.storage import database
from luna.memory import save,recall,facts
from luna.documents import ranked,documents


class ReleaseTests(unittest.TestCase):
    def test_chat_scope(self):
        from uuid import uuid4
        from luna.core import context,analyze
        from luna.engine import Engine
        db = self.db()
        marker = uuid4().hex
        with db:
            db.execute("INSERT INTO chats VALUES(1,'A','')")
            db.execute("INSERT INTO messages(chat,role,body,source) VALUES(1,'user',?,'')",('Где билеты '+marker+'?',))
        q = 'Где билеты?'
        self.assertFalse(recall(self.file,2,q))
        engine = Engine(self.root)
        self.addCleanup(engine.close)
        request = 'Вспомни, что я спрашивал в прошлых чатах про билеты'
        output = []
        args = output.append,lambda *_:None,lambda:False
        with self.assertRaises(ValueError):
            engine.answer([],request,[],(2,False),*args)
        tag = engine.answer([],request,[],(2,True),*args)
        self.assertIn(marker,output[0])
        history = [('user',request,''),('assistant',output[0],tag)]
        self.assertNotIn(marker,str(context(self.root,analyze(q,[],history),history,{},q,2,True)))

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.file = self.root/'history.sqlite3'

    def db(self):
        conn = database(self.root)
        self.addCleanup(conn.close)
        return conn

    def test_migration(self):
        old = sqlite3.connect(self.file)
        old.executescript("""CREATE TABLE preferences(key TEXT PRIMARY KEY,value TEXT);
            INSERT INTO preferences VALUES('notes','музыка');""")
        old.close()
        db = self.db()
        self.assertTrue((self.root/'history-0.1.sqlite3').exists())
        self.assertEqual(len(facts(db,'музыка')),1)
        save(db,'Интересы','кино',facts(db)[0][0])
        self.assertEqual(len(facts(self.db())),1)
        self.assertEqual(facts(self.db(),'музыка'),[])

    def test_explicit_memory(self):
        db = self.db()
        save(db,'Проекты','Север')
        save(db,'Проекты','Север')
        self.assertEqual(len(facts(db)),1)
        self.assertIn('Проекты: Север',recall(self.file,2,'проект',False))
        with db:
            db.execute('DELETE FROM facts')
        self.assertFalse(recall(self.file,2,'проект'))

    def test_recall_and_deletion(self):
        db = self.db()
        with db:
            db.execute("INSERT INTO chats VALUES(1,'тест','')")
            db.executemany("INSERT INTO messages(chat,role,body,source) VALUES(1,'user',?,'')",
                           [(f'парусник номер {n}',) for n in range(12)])
            db.execute("INSERT INTO messages(chat,role,body) VALUES(1,'assistant','парусник фантом')")
        self.assertFalse(recall(self.file,2,'парусник',False))
        for _ in range(2):
            rows = recall(self.file,2,'парусник',True)
            self.assertTrue(any('Сводка' in r for r in rows))
            self.assertNotIn('фантом',' '.join(rows))
            self.assertEqual(db.execute('SELECT count(*) FROM digests').fetchone()[0],2)
        with db:
            db.execute('DELETE FROM chats')
        self.assertFalse(recall(self.file,2,'парусник'))
        self.assertFalse(db.execute('SELECT * FROM digests').fetchall())

    def test_index(self):
        path = self.root/'file.txt'
        cache = self.root/'index.sqlite3'
        path.write_text('отчёт\n'*300+'Код 9876')
        result = ranked(path,'код',cache)
        self.assertIn('9876',result[0][0][1])
        with patch('luna.documents.parts',side_effect=AssertionError):
            self.assertEqual(result,ranked(path,'код',cache))
        path.write_text('Код 1234')
        self.assertIn('1234',ranked(path,'код',cache)[0][0][1])
        path.unlink()
        with self.assertRaises(ValueError):
            documents([path],'код',cache,lambda:False)

    def test_same_name(self):
        paths = []
        for i in ('a','b'):
            (self.root/i).mkdir()
            p = self.root/i/'a.md'
            p.write_text(i)
            paths.append(p)
        groups = documents(paths,'текст',None,lambda:False)
        self.assertNotEqual(groups[0][0],groups[1][0])
