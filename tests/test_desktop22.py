"""Isolated desktop inventory and synthetic ScreenCast generations."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from unittest import TestCase
from unittest.mock import Mock

from luna.access import Access
from luna.capture import Frame, ScreenCaptureManager
from luna.desktop import DesktopAgent
from luna.engine import Engine


class Desktop22(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = self.root = base/'Desktop'
        root.mkdir()
        engine = self.engine = Engine(base)
        self.addCleanup(engine.close)
        engine.access = Access(base)
        engine.tool_root = str(root)
        engine.access.grant(root,['list'])
        engine.screen = self.screen = ScreenCaptureManager(engine.access)
        engine.desktop = self.agent = DesktopAgent(engine)
        self.agent.inventory.root = root
        self.agent.windows.list = Mock(return_value=[dict(active=True,app='Kate',title='example')])
        self.screen.collect = Mock(side_effect=ValueError('cold portal'))
        self.agent.vision.analyze = Mock(return_value='image')

    def ask(self,question):
        chunks = []
        self.engine.answer([],question,[],(1,False),chunks.append,Mock(),lambda:False)
        return ''.join(chunks)

    def test_inventory(self):
        for i in range(40,0,-1):
            (self.root/f'item{i}.txt').touch()
        (self.root/'item0').mkdir()
        (self.root/'.hidden').touch()
        (self.root/'shortcut.desktop').touch()
        text = self.ask('Какие файлы на рабочем столе?')
        self.assertIn('5 из 41',text)
        self.assertEqual(self.ask('Какой седьмой файл на рабочем столе по имени?'),'item7.txt')
        self.screen.collect.assert_not_called()
        self.agent.vision.analyze.assert_not_called()

    def test_overview_never_starts_portal(self):
        self.assertIn('Kate',self.ask('Что у меня на рабочем столе?'))
        self.screen.collect.assert_not_called()

    def test_mismatched_frames(self):
        self.screen.source = 1
        self.screen.state = 'Активно'
        for age,session,source in [(5,self.screen.stop_event,1),(0,Event(),1),(0,self.screen.stop_event,2)]:
            with self.subTest(age=age,source=source):
                frame = Frame(b'test',3,monotonic()-age,source,(10,10),session)
                self.screen.collect.side_effect = None
                self.screen.collect.return_value = [frame]
                with self.assertRaises((ValueError,InterruptedError)):
                    self.agent.monitor(lambda:False)

    def test_overview_publishes_windows_first(self):
        self.screen.source = 1
        self.screen.state = 'Активно'
        chunks = []
        def collect(count,cancelled,*,expected_session):
            self.assertIn('Kate',''.join(chunks))
            self.assertIs(expected_session,self.screen.stop_event)
            return [Frame(b'test',4,monotonic(),1,(10,10),expected_session)]
        self.screen.collect.side_effect = collect
        chunks.append(self.agent.run(('overview',''),'Что у меня на рабочем столе?',Mock(),
                                     lambda:False,partial=chunks.append))
        self.assertEqual(''.join(chunks).count('Kate'),1)
        self.assertIn('На мониторе · image',''.join(chunks))

    def test_revoked_during_vision(self):
        self.screen.source = 1
        self.screen.state = 'Активно'
        self.screen.collect.side_effect = None
        self.screen.collect.return_value = [Frame(b'test',5,monotonic(),1,(10,10),self.screen.stop_event)]
        def revoke(*args,**kwargs):
            self.screen.stop_event.set()
            return 'stale answer'
        self.agent.vision.analyze.side_effect = revoke
        chunks = []
        with self.assertRaises(InterruptedError):
            self.agent.run(('screen_overview',''),'Что открыто на экране?',Mock(),
                           lambda:False,partial=chunks.append)
        self.assertIn('Kate',''.join(chunks))
        self.assertNotIn('stale answer',''.join(chunks))

    def test_expired_on_start(self):
        from luna.vision import StaleFrame
        self.screen.source=1
        self.screen.state='Активно'
        session=self.screen.stop_event
        self.screen.collect.side_effect=[[Frame(b'x',n,monotonic(),1,(10,10),session)] for n in (1,2)]
        self.agent.vision.analyze.side_effect=[StaleFrame('old'),'fresh']
        self.assertIn('fresh',self.ask('Что у меня на рабочем столе?'))
        self.assertEqual(self.screen.collect.call_count,2)
        self.assertTrue(all(c.kwargs['expected_session'] is session for c in self.screen.collect.call_args_list))
