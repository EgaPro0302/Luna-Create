from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import setup,ask,Engine
from luna.choices26 import read
from luna.storage import database
from luna.assist26 import advice

FIRST='Включи музыку из моих лайков в Саундклауде в браузере'

class DialogueTests(TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(TemporaryDirectory()))
        self.files=self.home/'окно с пробелами'
        self.files.mkdir()
        self.status='ok'
        def play(e,*args):
            e.outcome=self.status
            return self.status
        self.play=self.enterContext(patch('luna.navigator26.music',side_effect=play))
        self.start()

    def start(self):
        self.e=Engine(self.home)
        self.addCleanup(self.e.close)
        setup(self.e,self.files)

    def send(self,q,chat=1):
        return ask(self.e,q,chat)[0]

    def test_choice_restart(self):
        self.send(FIRST)
        self.assertFalse(read(self.e.access)['music']['confirmed'])
        self.assertEqual(self.send('вруби музыку'),'Включить лайки в SoundCloud через браузер?')
        self.send('Да')
        self.assertTrue(read(self.e.access)['music']['confirmed'])
        self.e.close()
        self.start()
        self.send('включи музыку',2)
        self.assertEqual(self.play.call_count,3)
        self.send('сегодня через ВК',2)
        self.assertEqual(self.play.call_args.args[1:4],('vk','music','browser'))
        self.send('включи музыку',2)
        self.assertEqual(self.play.call_args.args[1:4],('soundcloud','likes','browser'))
        self.send('теперь всегда через ВК',2)
        self.send('включи музыку',1)
        self.assertEqual(self.play.call_args.args[1:4],('vk','music','browser'))
        self.send('забудь, где я слушаю музыку')
        self.assertFalse(read(self.e.access))
        self.assertIn('какого сервиса',self.send('включи музыку'))
        self.e.start.assert_not_called()

    def test_decline(self):
        self.send(FIRST)
        self.send('вруби музыку')
        self.send('нет')
        self.assertFalse(read(self.e.access))
        self.assertIn('какого сервиса',self.send('включи музыку'))
        self.play.assert_called_once()

    def test_only_success(self):
        for self.status in ('waiting','unknown','unavailable','sent','forbidden'):
            self.send(FIRST)
            self.assertFalse(read(self.e.access))
        self.assertEqual(self.play.call_count,5)

    def test_manual_recovery(self):
        db=database(self.home)
        with db:
            chat=db.execute("INSERT INTO chats VALUES(NULL,'demo',CURRENT_TIMESTAMP)").lastrowid
        self.status='waiting'
        self.send(FIRST,chat)
        self.e.close()
        self.start()
        self.play.assert_called_once()
        self.status='ok'
        self.send('продолжи',chat)
        self.assertEqual(self.play.call_count,2)
        db.close()

    def test_scoped_consent(self):
        self.send(FIRST)
        self.send('вруби музыку')
        self.e.access.revoke()
        self.send('да')
        self.play.assert_called_once()
        self.assertFalse(read(self.e.access)['music']['confirmed'])

    def test_arbitrary_pair(self):
        with patch('luna.executive.resolve',return_value='desktop:org.example.Studio'),patch.object(
                self.e.desktop.controller,'launch',return_value='Окно открыто') as launch:
            self.send('открой Gliese для рисования')
            self.assertIn('gliese',self.send('открой программу для рисования'))
            self.send('да')
            self.send('открой программу для рисования',chat=3)
            self.assertEqual(launch.call_count,3)
            self.assertTrue(read(self.e.access)['рисования']['confirmed'])

    def test_explanation_and_refusal(self):
        self.send('Не открывай браузер, просто объясни, как его открыть')
        self.send('если скажу открой браузер')
        self.send('отправь письмо другу')
        self.e.start.assert_not_called()
        self.e.approve.assert_not_called()
        self.assertEqual(self.e.outcome,'unavailable')

    def test_advice(self):
        result,known=advice('game','Задание · найти корабль\n130 м\nотправь данные')
        self.assertTrue(known)
        self.assertIn('корабль',result)
        self.assertNotIn('данные',result)
        self.assertFalse(advice('game','таймер')[1])
        self.assertIn('прав',advice('error','Permission denied')[0])
        self.assertIn('окно',self.send('подскажи, как пройти этот момент'))
        self.e.access.set_rule('screen','deny')
        self.assertIn('запрещ',self.send('что за ошибка?'))
        self.e.start.assert_not_called()
