from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import Engine,ask,setup
from luna.config import MODEL
from luna.qwen35 import PROFILE


class Help22(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e=Engine(Path(tmp.name))
        self.addCleanup(self.e.close)
        setup(self.e,Path(tmp.name))

    def test_fast(self):
        with patch('luna.web.answer',side_effect=AssertionError), patch.object(
                self.e.desktop.inventory,'list',side_effect=AssertionError):
            for q,part in [('Что умеешь?','документ'),('Что ты умеешь?','Luna'),
                           ('Почему ты не видишь экран?','Захват'),('Проверь, всё ли работает','0.3.0')]:
                self.assertIn(part,ask(self.e,q)[0])
            self.e.approve.assert_not_called()
            self.e.start.assert_not_called()

    def test_profiles(self):
        self.e.model=PROFILE
        self.assertIn('не загружена',ask(self.e,'Какая ты модель?')[0])
        with patch.object(self.e,'process',Mock()),patch.object(self.e,'identity',(MODEL,)):
            self.e.process.poll.return_value=None
            self.assertIn('Lite',ask(self.e,'Какая ты модель?')[0])
            self.assertIn('Qwen2.5',ask(self.e,'А точное название?')[0])
