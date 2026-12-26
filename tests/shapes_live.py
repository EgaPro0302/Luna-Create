"""Qt page → PipeWire → Luna → both local VLMs. Substitute only portal selection."""
import json
from pathlib import Path
import secrets
import subprocess
import time
from unittest.mock import patch

from PySide6.QtGui import QImage
from luna.access import Access
from luna.capture import ScreenCaptureManager
from tempfile import TemporaryDirectory

name = 'luna-test-'+secrets.token_hex(8)
from threading import Thread
from PySide6.QtGui import QPainter,QColor
from PySide6.QtWidgets import QApplication,QWidget
from luna.engine import Engine
from luna.capture import Frame
from luna.vision import NAME
from luna.qwen35 import VISION


class TestPage(QWidget):
    circle = False

    def paintEvent(self,event):
        with QPainter(self) as p:
            p.fillRect(self.rect(),QColor('white'))
            if self.circle:
                p.setBrush(QColor('#009900'))
                p.setPen(QColor('#009900'))
                p.drawEllipse(180,100,280,280)
            else:
                p.fillRect(180,100,280,280,QColor('red'))

    def render_bytes(self):
        app.processEvents()
        img = self.grab().toImage().convertToFormat(QImage.Format_RGB888)
        return bytes(img.constBits())


app = QApplication([])
page = TestPage()
page.resize(640,480)
page.show()
payload = page.render_bytes()
source = subprocess.Popen(['gst-launch-1.0','-q','fdsrc','fd=0','do-timestamp=true',
    '!','rawvideoparse','format=rgb','width=640','height=480','framerate=10/1',
    '!','pipewiresink','mode=provide','client-name='+name,
    'stream-properties=props,node.name='+name+',media.class=Video/Source'],stdin=subprocess.PIPE)


def feed():
    while source.poll() is None:
        try:
            source.stdin.write(payload)
            source.stdin.flush()
        except BrokenPipeError:
            break
        time.sleep(.1)


Thread(target=feed,daemon=True).start()
try:
    for _ in range(40):
        time.sleep(.1)
        nodes = json.loads(subprocess.check_output(['pw-dump']))
        node = next((n['id'] for n in nodes if n['type']=='PipeWire:Interface:Node'
                     and n['info']['props'].get('node.name')==name), None)
        if node is not None:
            break
    assert node is not None
    launch = subprocess.Popen

    def launch_source(args, **kwargs):
        if not any(str(v).endswith("/portal.py") for v in args):
            return launch(args,**kwargs)
        code = """import json,sys
sys.path.insert(0,sys.argv[1])
import portal
portal.Gst.init(None)
options=json.loads(sys.stdin.readline())
try:
    portal.stream(-1,int(sys.argv[2]),options['fps'],options['width'],[])
except (InterruptedError, TimeoutError, RuntimeError):
    pass
"""
        return launch(['/usr/bin/python3','-I','-c',code,str(Path('src/luna').resolve()),str(node)], **kwargs)

    with TemporaryDirectory() as tmp, patch('luna.capture.subprocess.Popen', side_effect=launch_source) as calls:
        e = Engine(Path(tmp))
        e.access = Access(tmp)
        e.screen = manager = ScreenCaptureManager(e.access)
        e.approve = lambda *_:True

        def ask():
            output = []
            e.answer([],'Назови цвет и форму фигуры на экране',[],(1,False),
                     output.append,lambda *_:None,lambda:False)
            assert isinstance(manager.previous[1],Frame)
            print(e.vision_model,manager.previous[1].seq,output,flush=True)
            return ''.join(output).casefold().replace('ё','е')

        try:
            scores = []
            for e.vision_model in (NAME,VISION):
                for circle,color,shape in ((False,'красн','квадрат'),(True,'зелен','круг')):
                    page.circle = circle
                    payload = page.render_bytes()
                    time.sleep(.7)
                    answer = ask()
                    scores.append(color in answer and shape in answer)
            manager.stop(revoke=True)
            e.access.settings().setValue('preset','deny')
            try:
                ask()
            except ValueError as exc:
                assert 'запрещены' in str(exc)
                print('Denied OK',scores)
            else:
                raise AssertionError('Capture allowed')
            assert all(scores),scores
        finally:
            e.close()
finally:
    source.terminate()
    source.wait()
