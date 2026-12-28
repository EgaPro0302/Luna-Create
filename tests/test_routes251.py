"""Small deterministic tests. No model rate or answer quality assertions."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from luna.config import MODEL,LARGER_MODEL
from luna.qwen35 import PROFILE
from luna.core import analyze,route
from luna.tools import needs_planner
from luna.file_tools import execute
from luna.context import conversational,build
from luna.provenance import scoped
from luna.metrics import Trace

class Route(unittest.TestCase):
    def test_select_and_documents(self):
        names=[PROFILE,MODEL,LARGER_MODEL,PROFILE]
        with patch('luna.core.available_models',return_value=names):
            for selected in names:
                for q,paths in [('Назови океан',[]),('Сравни документы',['a.txt','b.txt']),
                                ('Новая тема. Что такое лёд?',[]),('Открой папку',[])]:
                    self.assertEqual(route(analyze(q,paths,[]),selected,MODEL,MODEL),selected)
    def test_no_planner_switch(self):
        with self.assertRaises(ValueError):Trace(selected_id=PROFILE).begin_call(MODEL,'planner')
        self.assertFalse(needs_planner('Объясни простыми словами почему лёд плавает'))
        self.assertTrue(needs_planner('Поясни ошибку и запиши решение в plan.md'))
        self.assertEqual(conversational('Обясни как рабоатет термометр'),'объясни как работает термометр')
    def test_effect_then_reread(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)/'synthetic'
            root.mkdir()
            yes=lambda *_:True
            execute(root,'create_file','test.txt','Исключение 42',yes)
            with self.assertRaises(InterruptedError):
                execute(root,'append_file','test.txt',' лишнее',yes,cancelled=lambda:True)
            self.assertIn('Исключение 42',execute(root,'read_file','test.txt','',yes))
            self.assertEqual((root/'test.txt').read_text(),'Исключение 42')
    def test_fifty_turns_and_exception(self):
        # Check the packer, with a deterministic fake tokenizer, not storage retrieval.
        import httpx,json
        def respond(request):
            body=json.loads(request.content)
            if 'messages' in body:return httpx.Response(200,json={'prompt':str(body['messages'])})
            return httpx.Response(200,json={'tokens':[1]*(len(body['content'])//2)})
        history=[]
        for i in range(25):
            history.extend([('user',f'пункт {i}',''),('assistant',f'срок {i}','')])
        history[-2]=('user','Поправка. Срок пятница','')
        groups=[(key,[('стр. 1','Общие условия'),('стр. 2','Исключение '+value)],2)
                for key,value in [('a.txt','семь'),('b.txt','восемь')]]
        with httpx.Client(transport=httpx.MockTransport(respond),base_url='http://localhost') as client:
            messages,_,_=build(client,8192,scoped(history,{}),'Сравни исключения',[],groups,lambda:False)
        self.assertEqual(messages[-3]['content'],history[-2][1])
        for expression in ['Исключение семь','Исключение восемь']:
            self.assertIn(expression,messages[-1]['content'])
    def test_explanation_and_mixed_actions(self):
        for q in ('Подробно объясни механизм образования осадков в атмосфере.',
                  'Кратко поясни строение клетки','Простыми словами расскажи про гравитацию'):
            self.assertFalse(needs_planner(q),q)
        for q in ('Подробно объясни и открой журнал','Кратко поясни, а потом закрой окно',
                  'Подробно объясни текст на экране', 'Подробно объясни историю и запусти браузер'):
            self.assertTrue(needs_planner(q),q)

    def test_final_template_cost_and_grammar(self):
        from luna.structure import format_options
        import os
        q='Какой сегодня день? Ответь одним словом.'
        with patch.dict(os.environ,LUNA_SYNTHETIC='0'):
            extra,options=format_options(q)
            self.assertEqual(extra,'\nДай прямой ответ одним словом без вступления и пунктуации.')
            self.assertEqual(options['temperature'],0)
        with patch.dict(os.environ,LUNA_SYNTHETIC='1',LUNA_WORD_LAB='1'):
            self.assertEqual(format_options(q),('',options))
        self.assertEqual(format_options('Ответь не одним словом.'),('',{}))
