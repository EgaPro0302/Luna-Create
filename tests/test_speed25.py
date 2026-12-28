from unittest import TestCase
from unittest.mock import Mock,patch
from luna.vision import inspect_screen
from luna.capture import ScreenCaptureManager
from benchmarks.way25 import score

class Speed(TestCase):
    def test_metric(self):
        samples=[(1.6,'…'),(2.1,'Ответ'),(3.4,'Париж')]
        self.assertEqual(score(samples,'Париж','Париж'),3.4)
        self.assertIsNone(score(samples,'Париж','Лондон'))

    @patch.dict('os.environ', LUNA_VISION_READY='1')
    def test_revoke_before_capture(self):
        host=Mock(vision=None)
        host.screen=ScreenCaptureManager(host.access)
        host.screen.state='Активно'
        with patch('luna.vision.verify'),patch('luna.vision.capture') as collect,patch('luna.vision.VisionEngine.server') as server:
            server.return_value.start.side_effect=lambda check:host.screen.stop_event.set()
            with self.assertRaises(InterruptedError):
                inspect_screen(host,'Что на экране?',Mock(),lambda:False)
            collect.assert_not_called()
