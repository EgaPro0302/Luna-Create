"""Real PipeWire and GStreamer with a synthetic source. No KDE or desktop access."""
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
source = subprocess.Popen(['gst-launch-1.0', '-q', 'videotestsrc', 'is-live=true', 'pattern=ball',
                           '!', 'video/x-raw,format=RGB,width=1280,height=720,framerate=25/1',
                           '!', 'pipewiresink', 'mode=provide', 'client-name='+name,
                           'stream-properties=props,node.name='+name+',media.class=Video/Source'])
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
        manager = ScreenCaptureManager(Access(tmp))
        manager.access.settings().setValue("width",1024)
        try:
            last = None
            for i in range(5):
                start = time.monotonic()
                frame, = manager.collect(1,lambda:False)
                image = QImage.fromData(frame)
                print(i, image.size(), round(time.monotonic()-start,3), flush=True)
                assert image.width()==1024 and image.height()==576 and frame != last
                last = frame
            calls.assert_called_once()
            manager.stop()
            manager.worker.join(5)
            assert not manager.worker.is_alive()
            manager.access.settings().setValue('eco', True)
            frames = manager.collect(3,lambda:False)
            assert len(set(frames))==3 and QImage.fromData(frames[-1]).width()==640
            source.terminate()
            manager.worker.join(10)
            assert manager.state=='Ошибка' and not manager.frames, manager.state
            print('Stop, restart, eco, source loss OK')
        finally:
            manager.stop(shutdown=True)
finally:
    source.terminate()
    source.wait()
