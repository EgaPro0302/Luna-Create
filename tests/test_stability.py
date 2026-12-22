"""Regression cases for corrupt or ambiguous input and interrupted requests."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from luna.text_index import blocks,search
from luna.documents import ranked


class StabilityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'данные.txt'
        self.cache = self.root/'documents.sqlite3'

    def test_across_read_boundary(self):
        self.path.write_text('x'*2476+' КЛЮЧЕВОЕ число 9071 '+'b'*5000)
        rows = list(blocks(self.path,lambda:False))
        self.assertTrue(any('КЛЮЧЕВОЕ число 9071' in t for _,_,t in rows))
        self.assertTrue(all(first==last==1 for first,last,_ in rows))
        self.assertTrue(any('9071' in t for _,t in ranked(self.path,'Ключевое число',self.cache)[0]))

    def test_no_phantom_tail(self):
        self.path.write_text('a'*2480)
        rows = list(blocks(self.path,lambda:False))
        self.assertFalse(rows[-2][2].endswith(rows[-1][2]) and len(rows[-1][2])<=96)

    def test_cp1251(self):
        self.path.write_bytes('Учебная встреча в 15:40'.encode('cp1251'))
        self.assertIn('встреча',ranked(self.path,'Встреча?',self.cache)[0][0][1])

    def test_repeated_lines_are_data(self):
        text = 'Платёж 100 рублей\n'*8+'Итог 800 рублей'
        self.path.write_text(text)
        rows,total = ranked(self.path,'Сколько платежей?',self.cache)
        self.assertEqual(total,1)
        self.assertEqual(rows[0][1].count('Платёж'),8)

    def test_reindex_rollback(self):
        self.path.write_text('Первый текст')
        ranked(self.path,'текст',self.cache)
        self.path.write_text('Обновлено\n'*3000)
        def broken(*args):
            yield 1,1,'неполный индекс'
            raise InterruptedError
        with patch('luna.text_index.blocks',broken), self.assertRaises(InterruptedError):
            search(self.path,'текст',self.cache,lambda:False)
        self.assertIn('Обновлено',ranked(self.path,'обновлено',self.cache)[0][0][1])

    def test_short_document(self):
        self.path.write_text('Привет!')
        self.assertEqual(ranked(self.path,'Изучи файл',self.cache),([('строка 1','Привет!')],1))

    def test_incomplete_stream_is_not_a_completed_answer(self):
        import httpx
        from luna.engine import Engine
        from luna.storage import database
        database(self.root).close()
        engine = Engine(self.root)
        self.addCleanup(engine.close)
        received = []

        def truncated(request):
            return httpx.Response(200,content=b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n')

        client = httpx.Client(transport=httpx.MockTransport(truncated),base_url='http://localhost')
        with patch.object(engine,'client',return_value=client),patch.object(engine,'start'), \
             patch('luna.engine.build',return_value=([],100,'')),self.assertRaisesRegex(RuntimeError,'прервала'):
            engine.answer([],'вопрос',[],(1,False),received.append,lambda _:None,lambda:False)
        self.assertEqual(received,['partial'])

    def test_similar_identifiers(self):
        rows = [f'Заказ ПАРТИЯ{i:05d}, количество {5000-i}.' for i in range(2400)]
        self.path.write_text('\n'.join(rows),encoding='utf-8-sig')
        for i in (27,1288,2335):
            query = f'Количество для партия{i:05d}?'
            found,_ = ranked(self.path,query,self.cache)
            self.assertIn(rows[i],found[0][1])

    def test_alphanumeric_memory(self):
        from luna.memory import save,recall
        from luna.storage import database
        db = database(self.root)
        try:
            save(db,'Факты','Артикул ГИТАРА991, материал клён')
            save(db,'Факты','Артикул ГИТАРА992, материал ясень')
            facts = recall(self.root/'history.sqlite3',1,'ГИТАРА991')
            self.assertEqual(len(facts),1)
            self.assertIn('клён',facts[0])
        finally:
            db.close()

    def test_numeric_input_keeps_unrelated_text(self):
        from luna.context import normalize_numbers
        self.assertEqual(normalize_numbers('Сколько будет девять минус шесть?'), 'Сколько будет 9 - 6?')
        for q in ['Название «Три плюс два»','Сколько будет стоить билет плюс багаж?',
                  'сто один плюс два','Сколько будет один плюс два миллиона?']:
            self.assertEqual(normalize_numbers(q),q)

    def test_exact_repeat_is_not_personal_memory(self):
        from luna.memory import recall
        from luna.storage import database
        db = database(self.root)
        request = 'Напиши историю о путешествии'
        with db:
            db.execute("INSERT INTO chats VALUES(1,'тест','')")
            db.execute("INSERT INTO messages(chat,role,body) VALUES(1,'user',?)",(request,))
        db.close()
        self.assertEqual(recall(self.root/'history.sqlite3',2,request),[])
