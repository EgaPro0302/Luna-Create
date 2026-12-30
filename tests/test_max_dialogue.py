"""Max must keep its identity, history boundaries and user-permission checks."""
import json
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import httpx
from luna import qwen35 as q
from luna.config import MODEL,LARGER_MODEL
from luna.core import analyze,route,context
from luna.context import build,system_prompt
from luna.provenance import history_for
from luna.storage import database
from luna.structure import format_options
from luna.tools import needs_planner


class MaxConversation(unittest.TestCase):
    def test_no_second_inference_for_plain_speech(self):
        for prompt in (
            'А теперь то же самое для Аргентины.', 'А если они лежали на столе?',
            'В гараже было 8 машин. Уехали 3. Сколько осталось?',
            'Перечисли три музыкальных инструмента.', 'После скидки цена 500 рублей. Как найти исходную цену?',
            'Что вернёт Python для len([1,2])?',
            'Как меня зовут?', 'Напиши функцию сортировки на Python.',
            'Кратко сравни глину и гранит.',
            'Реши задачу. Поезд шёл со скоростью 75 км в час.',
            'Пожалуйста, переведи на английский эту фразу.',
            'Давай придумаем три имени для кота.',
            'У меня два брата. Сколько у них сестёр?',
            'Где живут пингвины?', 'Зачем жуку крылья?', 'Сколько лет дереву?',
            'How does a solar panel work?', 'Скажи короче, в одном предложении.',
            'Кто быстрее, гепард или кошка?', 'А почему это так?', 'Мне нужна идея для подарка.',
        ):
            self.assertFalse(needs_planner(prompt),prompt)

    def test_still_detect_real_local_actions(self):
        for prompt in (
            'Пожалуйста, переименуй draft.txt в ответ.txt',
            'Как дела, а потом закрой окно?',
            'Напиши пример и сохрани его в файл',
            'А теперь прочитай его', 'И открой журнал', 'Пожалуйста, покажи рабочий стол',
            'А теперь посмотри на экран и объясни, что происходит',
            'Реши пример и запиши в result.md', 'А теперь удали этот документ',
            'Новая тема. Сделай снимок экрана.', 'Переведи на русский содержимое файла',
            'Помоги найти текст в папке проекта', 'How do I rename a file?',
        ):
            self.assertTrue(needs_planner(prompt),prompt)

    def test_workspace_max_is_a_floor_for_auto(self):
        choices=[MODEL,LARGER_MODEL,q.PROFILE]
        with patch('luna.core.available_models',return_value=choices),patch('luna.resources.memory',return_value={'MemAvailable':1}):
            for text in ('Привет','Обоснуй','Сравни планы','Кто ты?'):
                for warm in (None,MODEL,q.PROFILE):
                    self.assertEqual(route(analyze(text,[],[]),'Авто',q.PROFILE,warm),q.PROFILE)
            self.assertEqual(route(analyze('Привет',[],[]),MODEL,q.PROFILE),MODEL)
        with patch('luna.core.available_models',return_value=choices[:-1]):
            with self.assertRaises(ValueError):
                route(analyze('Ответь',[],[]),'Авто',q.PROFILE)

    def test_no_prompt_reduction_for_documents_or_legacy_profiles(self):
        client=SimpleNamespace(luna_engine=SimpleNamespace(model=q.PROFILE))
        full=system_prompt(client,documents=True)
        compact=system_prompt(client)
        self.assertLess(len(compact),len(full)//2)
        for term in ('Luna','личн','экран','файл','действ','поправк'):
            self.assertIn(term,compact)
        for model in (MODEL,LARGER_MODEL):
            client.luna_engine.model=model
            self.assertEqual(system_prompt(client),full)
        query='Назови овощ одним словом.'
        suffix,options=format_options(query,compact=True)
        self.assertEqual(suffix,'')
        self.assertEqual(options,format_options(query)[1])
        self.assertEqual(format_options('Не отвечай одним словом.',compact=True),('',{}))

    def test_50_complete_turns_from_sql_to_template(self):
        def respond(req):
            body=json.loads(req.content)
            if 'messages' in body:
                return httpx.Response(200,json={'prompt':json.dumps(body['messages'])})
            return httpx.Response(200,json={'tokens':[1]*len(body['content'].split())})
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            with closing(database(root)) as db,db:
                chat=db.execute("INSERT INTO chats(title) VALUES('Диалог')").lastrowid
                for i in range(51):
                    for role in ('user','assistant'):
                        db.execute("INSERT INTO messages VALUES(NULL,?,?,?,'')",(chat,role,f'{role}-{i}'))
                history=history_for(db,chat)
            self.assertEqual(len(history),100)
            question='А что в начале?'
            request=analyze(question,[],[])
            turns,memory=context(root,request,history,{},question,chat,False)
            with httpx.Client(transport=httpx.MockTransport(respond),base_url='http://localhost') as c:
                msgs,_,_=build(c,8192,turns,question,memory,[],lambda:False)
                self.assertEqual(msgs[1]['content'],'user-1')
                self.assertEqual(msgs[-2]['content'],'assistant-50')
                self.assertEqual(len(msgs),102)
            reset=analyze('Новая тема. Что такое ветер?',[],history)
            self.assertFalse(context(root,reset,history,{},question,chat,False)[0])

if __name__=='__main__':unittest.main()
