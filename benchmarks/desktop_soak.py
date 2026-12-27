"""Real PipeWire and GStreamer with a synthetic source. No KDE or desktop access."""
import json,sys
static="--static" in sys.argv
cycles=2 if static else 12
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
source = subprocess.Popen(['gst-launch-1.0', '-q', 'videotestsrc', 'is-live=true', 'pattern=black' if static else 'pattern=ball',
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
static="--static" in sys.argv
cycles=2 if static else 12,sys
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
            from desktop_p0 import setup, populate, ask, Engine, QUESTIONS
            import os,sys
            e = Engine(Path(tmp))
            root = Path(tmp)/'Desktop'
            root.mkdir()
            populate(root)
            setup(e,root)
            start = time.monotonic()
            duration = float(sys.argv[1]) if len(sys.argv)>1 else 1800
            def metrics():
                proc = Path('/proc/self')
                mem = {k:int(v.split()[0]) for k,v in (line.split(':') for line in
                       (proc/'smaps_rollup').read_text().splitlines()[1:]) if k in ('Rss','Pss')}
                return dict(**mem,fd=len(list((proc/'fd').iterdir())),threads=len(list((proc/'task').iterdir())),
                            children=len((proc/'task'/str(os.getpid())/'children').read_text().split()))
            print(metrics(),flush=True)
            try:
                for cycle in range(cycles):
                    times=[]
                    while not times or time.monotonic()-start < (cycle+1)*duration/cycles:
                        then = time.monotonic()
                        frame, = manager.collect(1,lambda:False)
                        assert frame.fresh and frame.resolution==(1024,576)
                        times.append(time.monotonic()-then)
                        assert ask(e,QUESTIONS[1])[0]=='4'
                        assert ask(e,QUESTIONS[3])[0]=='item7 — отчёт.pdf'
                        time.sleep(min(2,duration/cycles0))
                    manager.stop()
                    manager.worker.join(5)
                    assert not manager.worker.is_alive() and not manager.frames and not frame.fresh
                    print(cycle+1,len(times),round(max(times),3),round(time.monotonic()-start,1),metrics(),flush=True)
            finally:
                e.close()
        finally:
            manager.stop(shutdown=True)
finally:
    source.terminate()
    source.wait()
