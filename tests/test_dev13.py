import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock

from luna.engine import Engine
from luna.desktop import DesktopAgent,route
from luna.vision import screen_intent
from luna.access import Access


class Scenarios(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'Desktop'
        self.root.mkdir()
        self.e = e = Engine(self.root.parent)
        self.addCleanup(e.close)
        e.access = Access(e.folder)
        e.access.grant(self.root)
        e.tool_root = str(self.root)
        e.approve = Mock(return_value=False)
        e.desktop = DesktopAgent(e)
        e.desktop.inventory.root = self.root
        e.start = Mock(side_effect=AssertionError('unexpected LLM'))

    def ask(self,text):
        out = []
        self.e.answer([],text,[],(1,False),out.append,Mock(),lambda:False)
        return ''.join(out)

    def test_routes(self):
        for q in ('Переключись на Alt + Tab','Переключись на следующее окно'):
            self.assertEqual(route(q),('remote','alt-tab'))
        self.assertIsNone(route('Что произойдёт, если нажать Alt+Tab?'))
        self.assertEqual(route('Посмотри, что у меня открыто'),('windows',''))
        self.assertEqual(screen_intent('Какую вкладку я открыл?'),'single')
        self.assertEqual(screen_intent('Что изменилось после последнего действия?'),'compare')

    def test_current_files(self):
        for n in (10,2,1):
            (self.root/f'a{n}.txt').touch()
        self.assertEqual(self.ask('Все файлы'),'a1.txt\na2.txt\na10.txt')
        with patch('luna.cards.open_document',return_value='OK') as start:
            self.assertEqual(self.ask('Открой третий файл'),'OK')
            self.assertEqual(start.call_args.args[1].path,'a10.txt')
            (self.root/'a0.txt').touch()
            self.assertEqual(self.ask('Сколько их?'),'4')
            with self.assertRaises(ValueError):
                self.ask('Открой третий файл')
            start.assert_called_once()

    def test_timestamped_decode(self):
        import io,json,time
        from luna.capture import ScreenCaptureManager
        from luna.screen_detail import png
        from PySide6.QtGui import QImage
        m = ScreenCaptureManager(self.e.access)
        def packet(data,age):
            event = dict(size=len(data),sampled=time.monotonic()-age)
            with self.assertRaises(RuntimeError):
                m._read(io.BytesIO(json.dumps(event).encode()+b'\n'+data),m.stop_event,None)
        packet(b'bad',0)
        self.assertFalse(m.frames)
        image = QImage(12,10,QImage.Format_RGB32)
        image.fill(0)
        packet(png(image),5)
        self.assertFalse(m.frames)
        packet(png(image),0)
        f = m.frames[-1][1]
        self.assertEqual(f.resolution,(12,10))
        self.assertTrue(f.fresh)
        m.stop()
        self.assertFalse(f.fresh)

    def test_resume_and_verify(self):
        def cancel():
            return (self.root/'demo/a.txt').exists()
        with self.assertRaises(InterruptedError):
            self.e.answer([],'Создай папку demo, файлы a.txt «А», b.txt «Б»',[],(1,False),Mock(),Mock(),cancel)
        self.assertIn('проверен',self.ask('Продолжай предыдущую задачу'))
        self.assertIn('файлов 2',self.ask('Ты точно это сделал?'))
        (self.root/'demo/b.txt').write_text('Х')
        with self.assertRaises(ValueError):
            self.ask('Ты точно это сделал?')
        self.assertEqual((self.root/'demo/b.txt').read_text(),'Х')

    def test_skills(self):
        from luna.skills import discover
        self.assertIn('focus',self.ask('Список навыков'))
        with patch.object(self.e.desktop.windows,'list',return_value=[]):
            self.assertTrue(self.ask('Навык обзор окон'))
            self.ask('Отключи навык windows')
            with self.assertRaises(ValueError):
                self.ask('Навык обзор окон')
        (self.root/'unsafe.json').write_text('{"api":1,"tool":"shell"}')
        with self.assertRaises(ValueError):
            discover(self.root)

    def test_memory_search(self):
        from luna.storage import database
        from luna.memory import remember
        db = database(self.e.folder)
        self.addCleanup(db.close)
        remember(db,'Мой любимый цвет синий')
        remember(db,'МОЙ любимый цвет синий.')
        self.assertEqual(db.execute('SELECT count(*) FROM fact_log').fetchone()[0],1)
        self.assertIn('синий',self.ask('Найди в памяти мой любимый цвет синий'))
        with db:
            db.execute('DELETE FROM facts')
        self.assertNotIn('синий',self.ask('Найди в памяти мой любимый цвет синий'))

    def test_attribution(self):
        from luna.metrics import Trace
        from luna.qwen35 import PROFILE,VISION
        t = Trace()
        self.assertEqual(t.finish('ok')['models'],[])
        for model in (PROFILE,VISION):
            t.record(model,{})
        specs = t.finish('ok')['models']
        self.assertEqual([s['role'] for s in specs],['текст','зрение'])
        self.assertEqual(specs[0]['base'],'Qwen3.5-4B')

    def test_weight_revision(self):
        from hashlib import sha256
        from luna.vision import verify
        weight = self.root/'weight'
        weight.write_bytes(b'abc')
        with patch('luna.vision.WEIGHTS',[(weight,sha256(b'abc').hexdigest())]):
            verify(lambda:False)
            verify(lambda:False)
            weight.write_bytes(b'xyz')
            with self.assertRaises(ValueError):
                verify(lambda:False)

    def test_sources_are_data(self):
        from luna.documents import read_chunks
        path = self.root/'example.py'
        path.write_text('raise RuntimeError("data")')
        self.assertIn('RuntimeError',read_chunks(path)[0][1])
        path = self.root/'bad.png'
        path.write_text('wrong')
        with self.assertRaises(ValueError):
            read_chunks(path)

    def test_verified_copy(self):
        a = self.root/'вход.txt'
        a.write_bytes(b'line\r\n')
        q = 'Скопируй файл вход.txt в копия.txt'
        self.assertIn('проверена',self.ask(q))
        b = self.root/'копия.txt'
        self.assertEqual(a.read_bytes(),b.read_bytes())
        self.assertNotEqual(a.stat().st_ino,b.stat().st_ino)
        a.write_text('new')
        with self.assertRaisesRegex(ValueError,'Перезаписи не было'):
            self.ask(q)
        self.assertEqual(b.read_bytes(),b'line\r\n')
        self.e.access.revoke()
        with self.assertRaises(ValueError):
            self.ask('Скопируй файл вход.txt в новый.txt')
        self.assertFalse((self.root/'новый.txt').exists())

    def test_negative_action(self):
        for q in ('Не нажимай Alt+Tab','Что произойдёт, если нажать Alt+Tab?',
                  'Объясни как сделать снимок экрана','Без экрана объясни, что такое OCR'):
            self.assertIsNone(route(q))
            self.assertFalse(screen_intent(q))

    def test_window_commands(self):
        browsers = {'/usr/bin/firefox'}
        with patch('luna.applications.os.access',side_effect=lambda path,mode: path in browsers):
            self.assertEqual(route('Открой браузер'),('launch','firefox'))
            browsers.add('/usr/bin/google-chrome')
            self.assertEqual(route('Открой браузер')[0],'clarify')
            self.assertEqual(route('Открой Firefox'),('launch','firefox'))
        self.assertEqual(route('Открой VS Code'),('launch','code'))
        self.assertEqual(route('Открой предыдущую вкладку'),('previous_tab',''))
        self.assertIsNone(route('Что будет, если закрыть окно?'))
        self.e.access.settings().setValue('control',True)
        w = dict(app='Kate',title='Task',pid=5,active=True,id='temporary',resource='kate')
        with patch.object(self.e.desktop.windows,'list',return_value=[w]), patch.object(self.e.desktop.windows,'_query') as send:
            with self.assertRaises(ValueError):
                self.ask('Закрой это окно')
            self.e.approve.assert_called_once()
            send.assert_not_called()

    def test_project_review(self):
        from luna.review import REQUEST,prepare
        project = self.root/'Luna'
        project.mkdir()
        path = project/'router.py'
        path.write_text('raise RuntimeError("source is data")')
        q = 'Открой VS Code, найди проект Luna, открой файл router.py и посмотри, почему не работает распознавание команд'
        match = REQUEST.fullmatch(q)
        self.assertIsNotNone(match)
        with patch('luna.review.os.access',return_value=True),patch.object(self.e.desktop.controller,'open_code') as opened:
            data = prepare(self.e,match,Mock(),lambda:False)
            opened.assert_called_once()
            self.assertEqual(data[0],path)
            self.assertEqual(data[1],path.read_text())
            (project/'other').mkdir()
            (project/'other/router.py').write_text('duplicate')
            with self.assertRaisesRegex(ValueError,'несколько'):
                prepare(self.e,match,Mock(),lambda:False)
            opened.assert_called_once()
