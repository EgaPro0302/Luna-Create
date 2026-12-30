"""Protocol tests for per-turn thinking, mode isolation and clean visible output."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
from luna import thinking as t
from luna.config import MODEL,LARGER_MODEL
from luna.qwen35 import PROFILE,VISION
from luna.resources import Load,GIB
from luna.engine import Engine
from luna.metrics import current,Trace,caption
from luna.storage import database


class Modes(TestCase):
    def test_speed(self):
        for q in ('Привет!', 'Где живёт панда?', 'Что такое производная?', 'Что такое логика?', 'Что такое Python?', 'Что такое код Морзе?',
                  'Как называется столица Латвии?', 'Переведи слово «стол» на английский',
                  'Открой папку', 'Покажи ещё', 'Сколько всего файлов?', 'Сделай короче'):
            self.assertEqual(t.decide(t.AUTO,PROFILE,q).budget,0,q)
        for value in ('bad',None,False,[],42):
            self.assertEqual(t.normalize(value),t.AUTO)

    def test_tasks(self):
        for q in ('Докажи, что квадрат чётного числа делится на 4.',
                  'Напиши функцию на Python с двоичным поиском.',
                  'Что выведет этот код?', 'Исправь ошибку SQL', 'Реши уравнение 2x+1=5',
                  'Лена старше Вики. Вика старше Тани. Кто младше?', 'Логическая задача',
                  'Сначала сравни варианты, затем обоснуй выбор.',
                  'Сколько вариантов из 4 можно выбрать по 2?', 'Write a Python function.'):
            self.assertFalse(t.decide(t.FAST,PROFILE,q).budget)
            a=t.decide(t.AUTO,PROFILE,q)
            d=t.decide(t.DEEP,PROFILE,q)
            self.assertGreater(a.budget,0,q)
            self.assertGreater(d.budget,a.budget,q)
            self.assertLessEqual(d.budget,t.LIMIT)
        self.assertTrue(t.decide(t.DEEP,PROFILE,'Привет').budget)
        self.assertFalse(t.decide(t.DEEP,PROFILE,'Напиши 3 строки',constrained=True).budget)
        self.assertTrue(t.decide(t.AUTO,PROFILE,'Сравни условия',documents=True).budget)
        self.assertFalse(t.decide(t.AUTO,PROFILE,'Назови дату',documents=True).budget)
        self.assertTrue(t.decide(t.AUTO,PROFILE,'Что здесь?',review=True).budget)

    def test_measured_cpu_only(self):
        import os
        from luna.qwen35 import text_cpu_args
        with patch.dict(os.environ,LUNA_MAX_REPACK='0'),patch('pathlib.Path.read_text') as cpu:
            cpu.return_value='model name : 13th Gen Intel(R) Core(TM) i5-13420H'
            self.assertEqual(text_cpu_args(8192,4),['--no-repack'])
            self.assertFalse(text_cpu_args(4096,4))
            self.assertFalse(text_cpu_args(8192,3))
            with patch.dict(os.environ,LUNA_MAX_REPACK='1'):
                self.assertFalse(text_cpu_args(8192,4))
            cpu.return_value='another cpu'
            self.assertFalse(text_cpu_args(8192,4))
            cpu.side_effect=OSError
            self.assertFalse(text_cpu_args(8192,4))

    def test_light_profiles_and_pressure(self):
        for model in (MODEL,LARGER_MODEL):
            for mode in (t.AUTO,t.DEEP):
                p=t.decide(mode,model,'Реши уравнение')
                self.assertTrue(p.guide)
                self.assertFalse(p.budget)
                self.assertFalse(p.controls(model))
            self.assertFalse(t.decide(t.FAST,model,'Реши уравнение').guide)
        self.assertFalse(t.decide(t.DEEP,VISION,'Экран').controls(VISION))
        for load in (Load(available=2*GIB),Load(cpu_temp=82),Load(cpu=91)):
            for mode,n in ((t.AUTO,0),(t.DEEP,64)):
                p=t.decide(mode,PROFILE,'Напиши код на Python',load=load)
                self.assertEqual(p.budget,n)
                self.assertTrue(p.limited)

    def test_inline_code_is_not_an_action(self):
        from luna.tools import needs_planner
        for question in ('Какое число выведет программа Python?\nprint(1+5)',
                         'Что делает этот код?\nopen("file")', 'Напиши программу на Python для чтения файла.',
                         'Write a Python function to calculate a sum.'):
            self.assertFalse(needs_planner(question),question)
        for question in ('Исправь код в файле index.py','Напиши функцию и сохрани в файл',
                         'Объясни код из файла demo.py и запиши в note.txt'):
            self.assertTrue(needs_planner(question),question)

    def test_process_is_nonthinking_by_default(self):
        for vision in (False,True):
            flags=t.server_args(vision=vision)
            self.assertEqual(flags[flags.index('--reasoning')+1],'off' if vision else 'auto')
            self.assertIs(json.loads(flags[flags.index('--chat-template-kwargs')+1])['enable_thinking'],False)
            if not vision:
                self.assertIn('--no-reasoning-preserve',flags)
                self.assertIn('--reasoning-budget',flags)


class Stream(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        with closing(database(self.root)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'тест','')")
        self.e=Engine(self.root,model=PROFILE,output=256)
        self.addCleanup(self.e.close)
        self.n=25
        self.empty=False
        self.sent=[]
        self.templates=[]
        self.stop=False
        self.cancel_on_empty=False

    def transport(self,request):
        payload=json.loads(request.content)
        if request.url.path=='/apply-template':
            self.templates.append(payload)
            return httpx.Response(200,json={'prompt':json.dumps(payload['messages'],ensure_ascii=False)})
        if request.url.path=='/tokenize':
            return httpx.Response(200,json={'tokens':[1]*self.n})
        self.assertEqual(request.url.path,'/v1/chat/completions')
        self.sent.append(payload)
        deltas=[]
        if payload['chat_template_kwargs']['enable_thinking']:
            deltas=[dict(reasoning_content='never-save-this'),dict(reasoning='private'),dict(content='\n')]
        if self.cancel_on_empty:
            self.stop=True
        if not self.empty or (self.empty=='first' and len(self.sent)>1):
            deltas.extend([dict(content=v) for v in ['<thi','nk>hidden','</think>','Ни','на']])
        lines=[dict(choices=[dict(delta=d)]) for d in deltas]
        lines.append(dict(choices=[dict(delta={},finish_reason='stop')]))
        lines.append(dict(choices=[],usage=dict(prompt_tokens=self.n),timings=dict(prompt_n=self.n,predicted_n=5,predicted_ms=400)))
        return httpx.Response(200,text=''.join('data: '+json.dumps(d)+'\n\n' for d in lines)+'data: [DONE]\n\n')

    def ask(self,mode,question='Как зовут героиню? Ответь только именем.',paths=()):
        self.e.thinking=mode
        self.visible=[]
        self.progress=[]
        self.trace=Trace(selected_id=PROFILE)
        token=current.set(self.trace)
        try:
            c=httpx.Client(transport=httpx.MockTransport(self.transport),base_url='http://localhost')
            with patch.object(self.e,'client',return_value=c),patch.object(self.e,'start'), \
                 patch('luna.core.available_models',return_value=[PROFILE]):
                self.e.answer([],question,list(map(str,paths)),(1,True),self.visible.append,
                              lambda *_:None,lambda:self.stop,lambda _,s:self.progress.append(s))
        finally:
            current.reset(token)
        return self.trace.finish('ok')

    def test_toggle_same_engine_no_private_reasoning(self):
        for mode,active in ((t.FAST,False),(t.DEEP,True),(t.AUTO,False)):
            result=self.ask(mode)
            row=result['inference'][-1]
            control=self.sent[-1]['chat_template_kwargs']
            self.assertEqual(control,self.templates[-1]['chat_template_kwargs'])
            self.assertIs(control['enable_thinking'],active)
            self.assertEqual('grammar' in self.sent[-1],not active)
            self.assertEqual(self.sent[-1]['max_tokens'],256+row['thinking_budget']+(8 if active else 0))
            self.assertEqual(row['thinking_observed'],active)
            self.assertEqual(row['reasoning_chunks'],2 if active else 0)
            self.assertEqual(row['template_tokens'],self.n)
            self.assertEqual('Обдумываю ответ' in self.progress,active)
            self.assertIsNotNone(result['ttft'])
            self.assertEqual(''.join(self.visible),'Нина')
            for s in ('never-save-this','private','hidden','<think>'):
                self.assertNotIn(s,str(result)+str(self.progress)+str(self.visible))
            self.assertEqual('Глубокий' in caption(result),active)
            self.assertIn(t.LABELS[mode],t.details(result))
            self.assertEqual('лимит' in t.details(result),active)
            self.assertNotIn('never-save-this',t.details(result))

    def test_document_prompt_and_visible_allowance(self):
        f=self.root/'условия.txt'
        f.write_text('Согласовано 5 мая. Поправка 8 мая.')
        data=self.ask(t.AUTO,'Проанализируй изменения и укажи последнюю дату.',[f])
        self.assertEqual(data['inference'][-1]['task_category'],'documents')
        self.assertTrue(self.e.evidence['extracts'])
        self.assertIn('Поправка',self.sent[-1]['messages'][-1]['content'])
        self.assertIn('рассуждением',caption(data))

    def test_tight_context_has_no_silent_truncation(self):
        self.e.limit=4096
        for spare,expected in ((110,64),(8,0)):
            self.n=4096-256-16-spare
            r=self.ask(t.DEEP)['inference'][0]
            self.assertEqual(r['thinking_budget'],expected)
            self.assertTrue(r['thinking_limited'])
            self.assertLessEqual(self.sent[-1]['max_tokens']+self.n+16,4096)
        self.n=4096
        with self.assertRaisesRegex(ValueError,'контекст'):
            self.ask(t.DEEP)

    def test_one_fast_retry_after_finished_empty_thinking(self):
        self.empty='first'
        result=self.ask(t.DEEP)
        self.assertEqual(''.join(self.visible),'Нина')
        self.assertEqual([p['chat_template_kwargs']['enable_thinking'] for p in self.sent],[True,False])
        self.assertEqual(self.sent[0]['messages'],self.sent[1]['messages'])
        self.assertNotIn('grammar',self.sent[0])
        self.assertIn('grammar',self.sent[1])
        self.assertEqual(result['inference'][0]['state'],'empty')
        self.assertTrue(result['inference'][1]['empty_retry'])
        self.assertIn('быстром',t.details(result))

    def test_cancelled_stream_never_retries(self):
        self.empty=True
        self.cancel_on_empty=True
        self.ask(t.DEEP)
        self.assertEqual(self.visible,[])
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.trace.inference[0]['state'],'cancelled')
        self.assertIsNone(self.trace.ttft)

    def test_no_blank_success(self):
        self.empty=True
        with self.assertRaisesRegex(ValueError,'не вернула текст'):
            self.ask(t.DEEP)
        self.assertIsNone(self.trace.ttft)
        self.assertEqual(self.visible,[])
        self.assertEqual(len(self.sent),2)
