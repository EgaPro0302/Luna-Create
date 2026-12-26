from pathlib import Path
import io
import os
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import Mock,patch

from luna.access import Access,level
from luna.engine import Engine
from luna.file_tools import execute
from luna.tools import perform
from luna.structure import shape,render
from luna.vision import inspect_screen
from luna.capture import ScreenCaptureManager


class Desktop(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.files = self.root/'files'
        self.files.mkdir()
        self.engine = Engine(self.root)
        self.addCleanup(self.engine.close)
        self.engine.access = Access(self.root)
        self.engine.tool_root = str(self.files)
        self.engine.approve = Mock(return_value=False)

    def test_local_answers_without_model(self):
        self.engine.access.settings().setValue("internet","off")
        self.engine.access.grant(self.files)
        path = self.files/'Заметка.txt'
        path.write_text('начало')
        out = []
        with patch.object(self.engine,'start',side_effect=AssertionError):
            for q in ('Прочитай Заметка.txt.', 'Найди в интернете прогноз', 'Какая у тебя модель?'):
                self.engine.answer([],q,[],(1,False),out.append,Mock(),lambda:False)
            self.assertEqual(out[0].strip(),'начало')
            self.assertIn('нет доступа',out[1])
            self.assertIn('не загружена',out[2])
            with self.assertRaises(ValueError):
                self.engine.answer([],'Замени содержимое Заметка.txt на «новое»',[],(1,False),
                                   out.append,Mock(),lambda:False)
        self.assertEqual(path.read_text(),'начало')

    def test_manifest(self):
        self.engine.access.grant(self.files)
        out = []
        def ask(q):
            self.engine.answer([],q,[],(1,False),out.append,Mock(),lambda:False)
        prefix = 'Создай папку «Новый проект» и добавь в неё файлы '
        project = self.files/'Новый проект'
        for bad in ['a.txt «текст», ../b.md «текст»','a.txt «текст», data.json «bad»',
                    'a.txt «a», a.txt «b»', 'cmd.go «не шаблон»',
                    ', '.join(f'{i}.txt «a»' for i in range(12))]:
            with self.assertRaises(ValueError):
                ask(prefix+bad)
            self.assertFalse(project.exists())
        ask(prefix+'a.txt «первая\nвторая», readme.md «# План» и test.json «{"a":1}»')
        self.assertEqual((project/'a.txt').read_text(),'первая\nвторая')
        self.assertEqual((project/'test.json').read_text(),'{"a":1}')
        self.assertEqual(len(out),1)
        self.assertEqual(len(list(project.iterdir())),3)

    def test_resume_refuses_changed_files(self):
        self.engine.access.grant(self.files)
        q = 'Создай папку Test и файлы a.md «первый», b.md «второй»'
        first = self.files/'Test/a.md'
        with self.assertRaises(InterruptedError):
            self.engine.answer([],q,[],(1,False),Mock(),Mock(),first.exists)
        first.write_text('правка')
        with self.assertRaisesRegex(ValueError,'изменилось'):
            self.engine.answer([],q,[],(1,False),Mock(),Mock(),lambda:False)
        self.assertEqual(first.read_text(),'правка')
        self.assertFalse((self.files/'Test/b.md').exists())

    def test_go_plan(self):
        q = 'Создай папку для проекта, создай в ней структуру Go API и добавь README'
        result = []
        def ask(cancel=lambda:False):
            return self.engine.answer([],q,[],(1,False),result.append,Mock(),cancel)
        with self.assertRaises(ValueError):
            ask()
        self.engine.access.grant(self.files)
        project = self.files/'go-api'
        with self.assertRaises(InterruptedError):
            ask(lambda:(project/'go.mod').exists())
        self.assertFalse(result)
        self.assertIsNone(self.engine.receipt)
        self.assertEqual(ask(),'Локальные файлы')
        self.assertIn('/health',(project/'cmd/api/main.go').read_text())
        self.assertIn('go run',(project/'README.md').read_text())
        with self.assertRaises(ValueError):
            ask()
        self.assertEqual(len(result),1)

    def test_access(self):
        access = self.engine.access
        access.grant(self.files)
        again = Access(self.root)
        self.assertTrue(again.allows(self.files,'write_file'))
        self.assertFalse(again.allows(self.root,'write_file'))
        for name,num in [('read_file',1),('trash_file',2),('sudo',3),('shell',3)]:
            self.assertEqual(level(name),num)
        self.assertFalse(again.allows(self.files,'trash_file'))
        again.revoke()
        self.assertFalse(access.allows(self.files,'read_file'))
        with self.assertRaises(ValueError):
            access.grant('/etc')

    def test_real_trash(self):
        file = self.files/'note.txt'
        file.write_text('hello')
        with self.assertRaises(ValueError):
            execute(self.files,'trash_file','note.txt','',lambda *_:False)
        self.assertTrue(file.exists())
        subprocess.run([sys.executable,'-c',
            "from luna.file_tools import execute; import sys; execute(sys.argv[1],'trash_file','note.txt','',lambda *_:True)",
            str(self.files)],env={**os.environ,'XDG_DATA_HOME':str(self.root)},check=True)
        self.assertFalse(file.exists())
        self.assertEqual((self.root/'Trash/files/note.txt').read_text(),'hello')

    def test_content(self):
        (self.files/'one.txt').write_text('ТЕКСТ')
        (self.files/'two.txt').symlink_to(self.files/'one.txt')
        self.assertEqual(execute(self.files,'search_content','.','текст',lambda *_:True),'one.txt')

    def test_failed_verification(self):
        with patch('luna.file_tools.snapshot',return_value=b'oops'), self.assertRaisesRegex(ValueError,'Проверка записи'):
            execute(self.files,'create_file','note.txt','ok',lambda *_:True)

    def test_sequence(self):
        self.engine.access.grant(self.files)
        path = self.files/'notes.txt'
        path.write_text('Превет!')
        with patch('luna.tools.plan',return_value=dict(tool='proofread',path='notes.txt',value='')),patch('luna.tools.complete',return_value='Привет!'):
            perform(self.engine,None,'Исправь ошибки в notes.txt',1,Mock(),Mock(),lambda:False)
        self.assertEqual(path.read_text(),'Привет!')
        self.engine.approve.assert_not_called()
        self.assertEqual(len(self.engine.access.settings().value('journal',[],type=list)),3)

    def test_sentences(self):
        from luna.structure import sentences
        self.assertEqual(sentences('Опиши лес в трёх предложениях').splitlines()[0].count('sentence'),3)
        self.assertIsNone(sentences('Напиши на английском в двух предложениях'))
        self.assertIsNone(sentences('Опиши не в двух предложениях, а подробнее'))

    def test_shape(self):
        spec = shape('Напиши стих из восьми четверостиший')
        lines = [str(i) for i in range(32)]
        self.assertEqual([len(row.splitlines()) for row in render(spec,lines).split('\n\n')],[4]*8)
        with self.assertRaises(ValueError):
            render(spec,lines[:8])
        for text,kind in [('5 пунктов','list'),('5 разделов','sections'),('5 строк','verse')]:
            self.assertEqual(shape('Напиши '+text),(kind,5,1) if kind!='verse' else (kind,1,5))

    def test_no_pipewire(self):
        manager = ScreenCaptureManager(self.engine.access)
        with self.assertRaisesRegex(RuntimeError,'PipeWire'):
            manager._read(io.BytesIO(b'{"error":"PipeWire"}\n'), manager.stop_event, self.engine.access.settings())

    def test_reuse(self):
        self.engine.approve.return_value = True
        with patch('luna.vision.verify'),patch('luna.vision.capture',return_value='frame'),patch('luna.vision.describe',return_value='ok'),patch('luna.engine.Engine') as cls:
            server = cls.return_value
            server.process.poll.return_value = None
            for _ in range(2):
                self.assertEqual(inspect_screen(self.engine,'Что открыто?',Mock(),lambda:False),'ok')
            cls.assert_called_once()
            server.close.assert_not_called()
            self.engine.close()
            server.close.assert_called_once()

    def test_ambiguous_trash(self):
        self.engine.access.grant(self.files)
        for name in ('a.txt','b.txt'):
            (self.files/name).write_text('safe')
        call = dict(tool='trash_file',path='old.txt',value='')
        with patch('luna.tools.plan',return_value=call),self.assertRaisesRegex(ValueError,'Уточни'):
            perform(self.engine,None,'Удали старый TXT',1,Mock(),Mock(),lambda:False)
        self.assertEqual(len(list(self.files.iterdir())),2)
        self.engine.approve.assert_not_called()

    def test_one_trash_must_confirm(self):
        self.engine.access.grant(self.files)
        path = self.files/'one.txt'
        path.write_text('keep')
        call = dict(tool='trash_file',path='old.txt',value='')
        with patch('luna.tools.plan',return_value=call),self.assertRaisesRegex(ValueError,'отменено'):
            perform(self.engine,None,'Удали старый TXT',1,Mock(),Mock(),lambda:False)
        self.engine.approve.assert_called_once()
        self.assertEqual(path.read_text(),'keep')
