import tempfile
import unittest
from pathlib import Path
from luna.memory import remember, facts, recall
from luna.storage import database
from luna.context import conversational


class Personal(unittest.TestCase):
    def test_scoped_updates(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = database(root)
            try:
                for text in ['Меня зовут Олег','Моё имя — Антон','Проект Север','проект  север.',
                             'Моя задача — купить билеты','Мой любимый цвет синий','Мой любимый цвет — зелёный']:
                    remember(db,text)
                self.assertEqual(len(facts(db)),4)
                for text in ['Может быть я поеду','Меня зовут Пётр?']:
                    with self.assertRaises(ValueError):
                        remember(db,text)
            finally:
                db.close()
            path = root/'history.sqlite3'
            self.assertEqual(recall(path,3,'Как меня зовут?'),['Обо мне: Моё имя — Антон'])
            self.assertIn('билеты',recall(path,3,'Какие задачи?')[0])
            self.assertEqual(recall(path,3,'Как работает компас?'),[])

    def test_typos(self):
        self.assertEqual(conversational('обьясни как рабоатет радуга'),'объясни как работает радуга')
        self.assertEqual(conversational('Цитата «раскажи»'),'Цитата «раскажи»')

    def test_perspective(self):
        from luna.context import addressed
        self.assertEqual(addressed('Предпочтения: Мой любимый цвет синий.'),'Предпочтения: Твой любимый цвет синий.')
        for text in ['Сводка реплик пользователя. Мой дом','Проекты: Мой дом, мой сад','Факты: Моя мама меня встретила']:
            self.assertEqual(addressed(text),text)
