"""Unit tests for the client protocol. No desktop access."""
import io
import json
import tempfile
import time
import unittest
from unittest.mock import patch, Mock

from luna.access import Access
from luna.capture import ScreenCaptureManager
from luna.engine import Engine
from luna.vision import screen_intent, describe


class Capture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.access = Access(folder.name)
        self.manager = ScreenCaptureManager(self.access)
        self.addCleanup(self.manager.stop, shutdown=True)

    def test_live_reader(self):
        calls = []

        def feed(stop, previous, choose):
            calls.append(stop)
            while not stop.wait(.01):
                with self.manager.condition:
                    self.manager.frames.append((time.monotonic(), time.monotonic_ns()))
                    self.manager.condition.notify_all()

        with patch.object(self.manager, '_run', feed):
            frames = [self.manager.collect(1, lambda:False)[0] for _ in range(5)]
            self.assertEqual(len(set(frames)), 5)
            pair = self.manager.collect(2, lambda:False)
            self.assertEqual(pair[0], frames[-1])
            self.assertGreater(pair[1], frames[-1])
            self.assertEqual(len(calls), 1)
            self.assertEqual(len(self.manager.frames), 5)
            self.manager.stop()
            self.assertFalse(self.manager.frames)
            self.assertIsNone(self.manager.previous)
            self.manager.collect(1, lambda:False)
            self.assertEqual(len(calls), 2)

    def test_token_rotation_and_revocation(self):
        prefs = self.access.settings()
        prefs.setValue('restore', 'first')
        stop = self.manager.stop_event
        with self.assertRaises(RuntimeError):
            self.manager._read(io.BytesIO(b'{"error":"denied"}\n'), stop, prefs)
        self.assertEqual(prefs.value('restore'), 'first')
        ok = b'{"token":"second","persistent":true}\n'
        with self.assertRaises(RuntimeError):
            self.manager._read(io.BytesIO(ok+b'{"size":3}\nabc'), stop, prefs)
        self.assertEqual(prefs.value('restore'), 'second')
        self.assertEqual(self.manager.frames[-1][1], b'abc')
        self.manager.stop(revoke=True)
        self.manager._read(io.BytesIO(ok), stop, prefs)
        self.assertFalse(prefs.contains('restore'))
        self.assertFalse(self.manager.frames)

    def test_denied_no_retry(self):
        with patch('luna.capture.subprocess.Popen') as launch:
            proc = launch.return_value.__enter__.return_value
            proc.stdout = io.BytesIO(b'{"error":"denied"}\n')
            proc.poll.return_value = 2
            for _ in range(5):
                with self.assertRaisesRegex(ValueError, 'denied'):
                    self.manager.collect(1, lambda:False)
            launch.assert_called_once()
            self.assertEqual(self.manager.state, 'Ошибка')

    def test_route(self):
        for query, intent in [
                ('Посмотри, что сейчас на экране', 'single'),
                ('Что у меня на рабочем столе?', 'single'),
                ('Что у меня открыто?', 'single'),
                ('Посмотри на VS Code', 'single'),
                ('Что изменилось?', 'compare'),
                ('Следи за этим окном', 'watch'),
                ('Что происходит на экране?', 'watch'),
                ('Останови наблюдение', 'stop'),
                ('Что такое экран?', ''),
                ('Расскажи про VS Code', ''),
                ('Посмотри на мой рабочий стол', 'single'),
                ('Как сделать снимок экрана?', ''),
                ('Прочитай файл на рабочем столе', '')]:
            self.assertEqual(screen_intent(query), intent, query)

    def test_chat(self):
        engine = Engine()
        self.addCleanup(engine.close)
        engine.screen = self.manager
        with patch('luna.vision.screen_answer') as answer:
            for q in ('Что у меня на рабочем столе?', 'Останови наблюдение'):
                engine.answer([], q, [], (1,False), Mock(), Mock(), lambda:False)
            answer.assert_called_once()
            self.assertEqual(self.manager.state, 'Остановлено')

    def test_payload(self):
        images = ['data:image/png;base64,'+c for c in 'abc']
        with patch('luna.vision.complete') as complete:
            describe(None, images, 'Что происходит?')
            content = complete.call_args.args[2][-1]['content']
            self.assertEqual([item['image_url']['url'] for item in content[:-1]], images)
            with self.assertRaises(ValueError):
                describe(None, images*2, '?')

    def test_region_language(self):
        from luna.screen_detail import region,local_question,follow_region,digit_length
        self.assertEqual(region('справа сверху'),(1,-1))
        self.assertEqual(region('Слева и справа'),(0,0))
        self.assertEqual(region('по центру'),(2,2))
        self.assertEqual(local_question('Прочитай номер в правом верхнем углу экрана.'),'Прочитай номер.')
        self.assertEqual(digit_length('Только шесть цифр.'),6)
        self.assertFalse(follow_region('А слева?', []))
