import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from books import create
from luna.documents import ranked,documents
from luna.memory import save,recall
from luna.storage import database


class TextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.short,cls.special,cls.book,cls.spread = create(cls.root)
        cls.cache = cls.root/'index.db'

    def query(self,p,q):
        return '\n'.join(t for _,t in ranked(p,q,self.cache)[0])

    def test_book(self):
        self.assertGreater(self.book.stat().st_size,4000000)
        for q,term in [('Стартовый пароль','САПФИР'),('Какой минерал обнаружили на перевале?','азурит'),
                       ('Какой код тайника?','8462'),('Что в конце?','8462')]:
            self.assertIn(term,self.query(self.book,q))
        with patch('luna.text_index.blocks',side_effect=AssertionError):
            text = self.query(self.book,'Внимательно изучи этот файл и расскажи, о чём он')
            for term in ('САПФИР','7319','8462'):
                self.assertIn(term,text)

    def test_distributed(self):
        text = self.query(self.spread,'Отправление, пересадка и прибытие')
        for term in ('Тулы','Орле','Курск'):
            self.assertIn(term,text)

    def test_characters(self):
        self.assertIn('東京 • €42',self.query(self.special,'Москва'))
        self.assertIn('🪐',self.query(self.special,'Ёлка'))
        self.assertIn('73000',self.query(self.short,'бюджет'))
        self.assertIn('1–3',ranked(self.short,'цель',self.cache)[0][0][0])

    def test_long_line(self):
        p = self.root/'длинная.txt'
        p.write_text(' '.join(['стена']*102)+' пароль РАДУГА '+'запись '*5000+' ответ БЕРЕГ')
        self.assertIn('РАДУГА',self.query(p,'пароль'))
        self.assertIn('БЕРЕГ',self.query(p,'ответ'))

    def test_errors(self):
        p = self.root/'error.txt'
        for data in (b'',b'abc\0binary'):
            p.write_bytes(data)
            with self.assertRaisesRegex(ValueError,'error.txt'):
                documents([p],'текст',self.cache,lambda:False)
        p.write_text('ключи')
        with self.assertRaises(InterruptedError):
            self.query_cancel(p)
        self.assertIn('ключи',self.query(p,'ключи'))

    def query_cancel(self,p):
        ranked(p,'',self.cache,lambda:True)

    def test_decisions(self):
        db = database(self.root)
        self.addCleanup(db.close)
        db.execute("INSERT INTO chats VALUES(1,'тест','')")
        for msg in ['План поездки','Решили взять поезд.','Нельзя брать багаж.','Нужен билет.','Как добраться?','Оставляем маршрут.']:
            db.execute("INSERT INTO messages(chat,role,body) VALUES(1,'user',?)",(msg,))
        save(db,'Факты','Мой любимый цвет бирюзовый')
        save(db,'Проекты','Судно Альбатрос')
        data = recall(self.root/'history.sqlite3',2,'Какой мой любимый цвет? Что решили про поезд?',True)
        self.assertIn('бирюзовый',data[0])
        self.assertNotIn('Альбатрос',str(data))
        self.assertIn('Решение: Решили взять поезд.',str(data))
        self.assertIn('Условие: Нельзя брать багаж.',str(data))

    def test_chat_delete_keeps_facts(self):
        root = self.root/'delete'
        db = database(root)
        db.execute("INSERT INTO chats VALUES(1,'чат','')")
        db.execute("INSERT INTO attachments VALUES(1,'test.txt')")
        db.execute("INSERT INTO drafts VALUES(1,'черновик')")
        save(db,'Факты','Мой любимый цвет бирюзовый')
        with db:
            db.execute("DELETE FROM chats WHERE id=1")
        db.close()
        db = database(root)
        self.addCleanup(db.close)
        for table in ('drafts','attachments'):
            self.assertFalse(db.execute('SELECT * FROM '+table).fetchall())
        self.assertIn('бирюзовый',recall(root/'history.sqlite3',2,'Любимый цвет?')[0])
