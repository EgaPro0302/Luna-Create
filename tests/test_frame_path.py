import io,json,struct,tempfile,time,unittest
from unittest.mock import MagicMock,patch
from PySide6.QtGui import QImage
from luna.access import Access
from luna.capture import ScreenCaptureManager,decoded
from luna.screen_detail import png,crop
from luna.vision import changes,encode,VisionEngine

class Frames(unittest.TestCase):
    def test_trace_has_no_pixels(self):
        from luna.metrics import Trace
        self.send(self.a)
        trace = Trace(request_id='test')
        trace.capture(self.m.frames[-1][1])
        data = trace.finish('ok')
        self.assertEqual(data['frames'][0]['sequence'],1)
        self.assertEqual(data['frames'][0]['resolution'],(128,96))
        self.assertEqual(set(data['frames'][0]),{'session','source','sequence','sampled','received','resolution','format'})
        self.assertNotIn('base64',json.dumps(data))

    def test_age(self):
        self.m.state = 'Активно'
        self.assertIn('Нет подтверждённого',self.m.status_text)
        self.send(self.a)
        self.assertIn('кадр №1',self.m.status_text)
        frame = self.m.frames[-1][1]
        with patch('luna.capture.monotonic',return_value=frame.sampled+31):
            self.assertIn('Актуальность не подтверждена',self.m.status_text)
        self.m.stop()
        self.assertNotIn('кадр',self.m.status_text)

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.m=ScreenCaptureManager(Access(temp.name))
        self.addCleanup(self.m.stop,shutdown=True)
        image=QImage(128,96,QImage.Format_RGBA8888)
        image.fill('white')
        self.a=png(image)
        image.setPixelColor(0,0,'blue')
        self.b=png(image)

    def send(self,data=None,error='завершён'):
        event=dict(sampled=time.monotonic())
        if data is None:
            event.update(same=True)
        else:
            event.update(size=len(data))
        with self.assertRaisesRegex(RuntimeError,error):
            self.m._read(io.BytesIO(json.dumps(event).encode()+b'\n'+(data or b'')),self.m.stop_event,None)

    def test_bounded(self):
        self.send(self.a)
        a=self.m.frames[-1][1]
        self.send(self.b)
        b=self.m.frames[-1][1]
        with patch.object(QImage,'fromData',side_effect=AssertionError):
            self.assertEqual(changes(a,b),(0,0,1,1,1))
            decoded(b).fill('black')
            self.assertEqual(changes(a,b),(0,0,1,1,1))
            self.assertEqual(encode(crop(b,(0,0))),encode(decoded(b)))
            self.send()
        self.assertIsNone(a._decoded)
        self.assertEqual(changes(a,b),(0,0,1,1,1))
        repeat=self.m.frames[-1][1]
        self.assertGreater(repeat.seq,b.seq)
        self.assertEqual(repeat,b)
        self.m.stop()
        self.assertFalse(repeat.fresh)

    def test_invalid(self):
        self.send(self.a[:16]+struct.pack('>II',100000,100000)+self.a[24:],'разрешение')
        self.send(None,'исходного')
        self.send(self.a[:20],'повреждён')
        self.assertFalse(self.m.frames)

    def test_stale_and_revoked(self):
        self.send(self.a)
        frame=self.m.frames[-1][1]
        engine=MagicMock(screen=self.m,access=self.m.access)
        engine.vision.process.poll.return_value=None
        frame.sampled-=4
        with patch('luna.vision.describe',side_effect=AssertionError),self.assertRaisesRegex(ValueError,'устарел'):
            VisionEngine(engine).analyze(frame,'q',MagicMock(),lambda:False)
        self.send(self.b)
        frame=self.m.frames[-1][1]
        def revoke(*args,**kw):
            self.m.stop()
            return 'late'
        with patch('luna.vision.describe',side_effect=revoke),self.assertRaises(InterruptedError):
            VisionEngine(engine).analyze(frame,'q',MagicMock(),lambda:False)
        self.assertIsNone(self.m.analysis)

    def test_cold_model_refreshes_once(self):
        from luna.vision import screen_answer
        self.send(self.a)
        first=self.m.frames[-1][1]
        self.send(self.b)
        second=self.m.frames[-1][1]
        engine=MagicMock(screen=self.m,access=self.m.access)
        engine.vision.process.poll.return_value=None
        def load(*_):
            first.sampled-=5
        engine.vision.start.side_effect=load
        result=[]
        with patch.object(self.m,'collect',side_effect=[[first],[second]]) as collect, \
             patch('luna.vision.describe',return_value='fresh') as model:
            screen_answer(engine,'Что видно на экране?',result.append,MagicMock(),lambda:False)
        self.assertEqual(collect.call_count,2)
        self.assertIs(collect.call_args.kwargs['expected_session'],self.m.stop_event)
        self.assertEqual(model.call_args.args[1],[encode(second)])
        model.assert_called_once()
        engine.vision.close.assert_not_called()
        self.assertIn('fresh',result[0])

    def test_refresh_never_starts_session(self):
        with patch.object(self.m,'start',side_effect=AssertionError):
            with self.assertRaises(InterruptedError):
                self.m.collect(1,lambda:False,expected_session=self.m.stop_event)
