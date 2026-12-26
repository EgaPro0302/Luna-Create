import io,json,struct,tempfile,time,unittest
from unittest.mock import MagicMock,patch
from PySide6.QtGui import QImage
from luna.access import Access
from luna.capture import ScreenCaptureManager,decoded
from luna.screen_detail import png,crop
from luna.vision import changes,encode,VisionEngine

class Frames(unittest.TestCase):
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
