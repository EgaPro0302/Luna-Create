"""Correctness boundaries, without timing assertions or access to a real desktop."""
import io
import json
from pathlib import Path
import tempfile
from unittest.mock import MagicMock, Mock, patch
import unittest

import httpx
from PySide6.QtGui import QImage
from PySide6.QtCore import QBuffer,QIODevice
from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.engine import Engine
from luna.file_tools import execute
from luna.inventory import DesktopInventory
from luna.resources import GIB,Load,ResourceManager
from luna.tools import complete,needs_planner
from luna.vision import changes,capture,VisionEngine


def png(x):
    image = QImage(100,70,QImage.Format_RGB32)
    image.fill('white')
    image.setPixel(x,2,0xff000000)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    assert image.save(buf,'PNG')
    return bytes(buf.data())


class Performance(unittest.TestCase):
    def test_disconnect_keeps_server(self):
        import socket
        from luna.engine import serving
        e = self.engine
        left,right = socket.socketpair()
        with left,right,patch.object(e,'_kill') as kill:
            with serving(e):
                e.stream_socket = left
                e.cancel_request()
                right.settimeout(.5)
                self.assertEqual(right.recv(1),b'')
            self.assertIsNone(e.stream_socket)
            kill.assert_not_called()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)/'files'
        self.root.mkdir()
        e = self.engine = Engine(Path(folder.name))
        self.addCleanup(e.close)
        e.access = Access(folder.name)
        e.tool_root = str(self.root)
        e.access.grant(self.root,['list'])
        e.approve = Mock(return_value=False)
        e.screen = ScreenCaptureManager(e.access)

    def test_directory_reuse(self):
        inv = DesktopInventory(self.engine)
        inv.root = self.root
        f = self.root/'one.txt'
        f.write_text('a')
        def ask():
            return inv.list('Какие файлы на рабочем столе подробно?',lambda:False)
        self.assertIn('1 Б',ask())
        f.write_text('abcd')
        with patch('os.scandir',side_effect=AssertionError):
            self.assertIn('4 Б',ask())
        f.unlink()
        f.symlink_to(self.engine.access.file)
        self.assertNotIn('one.txt',ask())
        (self.root/'two.txt').touch()
        self.assertIn('two.txt',ask())
        self.engine.access.revoke()
        with self.assertRaises(ValueError):
            ask()

    def test_recursive_updates(self):
        inv = DesktopInventory(self.engine)
        inv.root = self.root
        child = self.root/'nested'
        child.mkdir()
        def ask():
            return inv.list('Найди файл отчёт',lambda:False)
        self.assertNotIn('отчёт.txt',ask())
        target = child/'отчёт.txt'
        target.touch()
        self.assertIn('отчёт.txt',ask())
        target.unlink()
        self.assertNotIn('отчёт.txt',ask())

    def test_stream_search(self):
        f = self.root/'huge.txt'
        f.write_text('a'*65535+'Встреча')
        def search():
            return execute(self.root,'search_content','.','встреча',lambda *_:True)
        self.assertIn('huge',search())
        with f.open('ab') as out:
            out.write(b'\xff')
        self.assertNotIn('huge',search())

    def test_pixel_changes(self):
        a,b = png(1),png(2)
        self.assertEqual(changes(a,b),(1,2,3,3,2))
        m = Mock()
        m.collect.return_value = [a,a]
        self.assertEqual(capture(lambda:False,m,2),[])
        m.collect.return_value = [a,a,b]
        self.assertEqual(len(capture(lambda:False,m,3)),2)

    def test_duplicate_packet(self):
        m = self.engine.screen
        buf = io.BytesIO(b'{"size":3}\nabc{"same":true}\n')
        with self.assertRaises(RuntimeError):
            m._read(buf,m.stop_event,self.engine.access.settings())
        self.assertEqual(len(m.frames),1)
        self.assertEqual(m.frames[-1][1],b'abc')

    def test_exact_answer_scope(self):
        e = self.engine
        e.vision = MagicMock()
        e.vision.process.poll.return_value = None
        with patch('luna.vision.describe',return_value='ответ') as describe:
            for img,q in [(1,'q'),(1,'q'),(2,'q'),(2,'other')]:
                VisionEngine(e).analyze(png(img),q,Mock(),lambda:False)
            self.assertEqual(describe.call_count,3)
            e.screen.stop(revoke=True)
            self.assertIsNone(e.screen.analysis)
            with self.assertRaises(InterruptedError):
                VisionEngine(e).analyze(png(2),'other',Mock(),lambda:False)

    def test_pressure(self):
        self.assertTrue(Load(cpu_temp=90).pressure)
        self.assertTrue(Load(available=GIB).pressure)
        self.assertTrue(Load(cpu=95).pressure)
        self.assertFalse(Load().pressure)
        resources = ResourceManager(self.engine)
        self.assertIn('н/д',resources.summary())
        with patch('luna.resources.memory',return_value={'MemAvailable':GIB}),patch('subprocess.Popen') as start:
            with self.assertRaisesRegex(ValueError,'RAM'):
                self.engine.start()
            start.assert_not_called()

    def test_tool_guard(self):
        self.assertFalse(needs_planner('Объясни в двух предложениях, почему меняются времена года.'))
        self.assertTrue(needs_planner('Поясни ошибку и открой журнал'))
        self.assertFalse(needs_planner('Назови столицу Франции.'))
        self.assertFalse(needs_planner('Как работает радуга?'))
        self.assertTrue(needs_planner('Как работает программа на экране?'))
        self.assertTrue(needs_planner('Привет, создай файл.'))
        self.assertTrue(needs_planner('Расскажи про report.txt'))
        self.assertTrue(needs_planner('Объясни что на экране'))

    def test_stream(self):
        def receive(req):
            self.assertTrue(json.loads(req.content)['stream'])
            return httpx.Response(200,text='data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n')
        pieces = []
        with httpx.Client(transport=httpx.MockTransport(receive),base_url='http://localhost') as client:
            self.assertEqual(complete(client,'test',[],10,stream_piece=pieces.append),'ok')
        self.assertEqual(pieces,['ok'])
