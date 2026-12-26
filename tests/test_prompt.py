"""Capture serialized HTTP payloads after real retrieval, scope filtering and budgeting."""
from contextlib import closing
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import httpx
from PySide6.QtGui import QGuiApplication,QPainter,QPdfWriter
from luna.engine import Engine
from luna.memory import remember
from luna.storage import database
from luna.provenance import history_for


class Prompt(unittest.TestCase):
    def test_budget_complete_suffix(self):
        from luna.context import build
        history = [(role,str(i)+' слово '*50,'') for i in range(25) for role in ('user','assistant')]
        with httpx.Client(transport=httpx.MockTransport(self.transport),base_url='http://localhost') as client:
            for n in (0,1,6,12,19,20):
                def pack(rows,limit=8192):
                    return build(client,limit,rows,'Вопрос',[],[],lambda:False)
                expected,tokens,_ = pack(history[-2*n:] if n else [])
                result,used,_ = pack(history,tokens+528)
                self.assertEqual(expected,result)
                self.assertEqual(used,tokens)

    @classmethod
    def setUpClass(cls):
        cls.app=QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.a=self.root/'a.pdf'
        self.b=self.root/'b.txt'
        self.c=self.root/'c.md'
        self.b.write_text('MARKTXT789')
        self.c.write_text('MARKMD456')
        pdf=QPdfWriter(str(self.a))
        painter=QPainter(pdf)
        painter.drawText(100,300,'MARKPDF123')
        painter.end()
        self.initialize(self.root,'Задача KEYFIRST')

    def initialize(self,folder,fact):
        with closing(database(folder)) as db,db:
            db.execute("INSERT INTO chats VALUES(1,'тест','')")
            remember(db,fact)

    def transport(self,request):
        payload=json.loads(request.content)
        if request.url.path=='/apply-template':
            return httpx.Response(200,json={'prompt':json.dumps(payload['messages'],ensure_ascii=False)})
        if request.url.path=='/tokenize':
            return httpx.Response(200,json={'tokens':payload['content'].split()})
        self.assertEqual(request.url.path,'/v1/chat/completions')
        self.sent=json.dumps(payload['messages'],ensure_ascii=False)
        chunk = {'choices':[{'delta':{'content':'ok'},'finish_reason':'stop'}]}
        stream = getattr(self,'stream','data: '+json.dumps(chunk)+'\n\ndata: [DONE]\n\n')
        return httpx.Response(200,text=stream)

    def test_incomplete_or_unsafe_stream(self):
        self.stream = 'data: [DONE]\n\n'
        with self.assertRaises(RuntimeError):
            self.ask([])
        self.stream = 'data: {"choices":[{"delta":{"function_call":{"name":"write"}}}]}\n'
        with self.assertRaises(ValueError):
            self.ask([])

    def ask(self,files,question='Код?',chat=1):
        self.sent=''
        with closing(database(self.root)) as db,db:
            history=history_for(db,chat)
            engine=Engine(self.root)
            try:
                client=httpx.Client(transport=httpx.MockTransport(self.transport),base_url='http://localhost')
                with patch.object(engine,'client',return_value=client),patch.object(engine,'start'):
                    source=engine.answer(history,question,list(map(str,files)),(chat,True),
                                         lambda _:None,lambda _:None,lambda:False)
                db.execute("INSERT INTO messages VALUES(NULL,?,'user',?,?)",(chat,question,source))
                key=db.execute("INSERT INTO messages VALUES(NULL,?,'assistant',?,?)",
                               (chat,'RESPONSE'+str(len(history)),source)).lastrowid
                if engine.evidence:
                    db.execute('INSERT INTO evidence VALUES(?,?)',(key,json.dumps(engine.evidence)))
            finally:
                engine.close()
        return self.sent

    def test_switch_follow_and_reset(self):
        a,b,c=self.a,self.b,self.c
        for paths in ([a],[b],[a],[a,b,c]):
            payload=self.ask(paths)
            for path,marker in ((a,'MARKPDF123'),(b,'MARKTXT789'),(c,'MARKMD456')):
                self.assertEqual(marker in payload,path in paths)
        self.ask([a,b,c],'Только b.txt')
        follow=self.ask([a,b,c],'Продолжи')
        self.assertIn('MARKTXT789',follow)
        self.assertIn('RESPONSE8',follow)
        self.assertNotIn('MARKPDF123',follow)
        self.assertNotIn('MARKMD456',follow)
        self.assertNotIn('MARK',self.ask([a,b,c],'Новая тема. Привет'))
        with closing(database(self.root)) as db,db:
            db.execute("INSERT INTO chats VALUES(2,'новый','')")
        self.assertNotIn('MARK',self.ask([],'Код?',2))

    def test_changed_deleted(self):
        self.ask([self.b])
        self.b.write_text('NEW777')
        payload=self.ask([self.b])
        self.assertIn('NEW777',payload)
        self.assertNotIn('MARKTXT789',payload)
        self.assertNotIn('RESPONSE0',payload)
        self.b.unlink()
        with self.assertRaises(ValueError):
            self.ask([self.b])
        self.assertFalse(self.sent)

    def test_workspace(self):
        self.assertIn('KEYFIRST',self.ask([self.b],'Задача и код файла?'))
        self.root=self.root/'second'
        self.initialize(self.root,'Задача KEYSECOND')
        payload=self.ask([],'Задача и код файла?')
        self.assertIn('KEYSECOND',payload)
        self.assertNotIn('KEYFIRST',payload)
        self.assertNotIn('MARKTXT789',payload)

    def test_new_topic(self):
        self.ask([],'OLDTOKEN')
        self.assertNotIn('OLDTOKEN',self.ask([],'Новая тема. Поговорим о море'))
        self.assertNotIn('OLDTOKEN',self.ask([],'Продолжи'))
