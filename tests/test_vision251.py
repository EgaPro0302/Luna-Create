from time import monotonic
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock,patch
from luna.vision import VisionEngine,StaleFrame
from luna.capture import Frame,ScreenCaptureManager
from luna.access import Access
from luna.engine import Engine

class Source(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e=e=Engine()
        self.addCleanup(e.close)
        e.access=Access(tmp.name)
        e.screen=m=ScreenCaptureManager(e.access)
        m.source=1
        self.f=Frame(b'x',1,monotonic(),1,(20,20),m.stop_event)
        self.f.generation=m.generation

    def reject(self,exc,frames):
        with patch('luna.vision.describe') as describe,self.assertRaises(exc):
            VisionEngine(self.e).respond(['fixture'],'?',Mock(),lambda:False,frames=frames)
        describe.assert_not_called()

    def test_source(self):
        self.f.source=2
        self.reject(InterruptedError,[self.f])
    def test_generation(self):
        self.e.screen.generation+=1
        self.reject(InterruptedError,[self.f])
    def test_sequence(self):
        self.reject(InterruptedError,[self.f,self.f])
    def test_age(self):
        self.f.sampled-=4
        self.reject(StaleFrame,[self.f])

    def test_analysis_never_opens_portal(self):
        from luna.vision import inspect_screen
        with patch.object(self.e.screen,'start',side_effect=AssertionError), self.assertRaises(InterruptedError):
            inspect_screen(self.e,'Прочитай текст на экране',Mock(),lambda:False)

    def test_unknown_visual_profile_never_falls_back(self):
        from luna.vision import prepare
        self.e.vision_model='removed-vision-profile'
        with patch('luna.vision.verify') as verify,self.assertRaisesRegex(ValueError,'профиль зрения'):
            prepare(self.e,lambda:False)
        verify.assert_not_called()
        self.assertEqual(self.e.vision_model,'removed-vision-profile')
