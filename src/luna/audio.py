"""Small stereo cues through Fedora's PulseAudio-compatible server, including PipeWire."""
from array import array
from time import monotonic
from math import sin,pi,exp
import shutil
import wave
from PySide6.QtCore import QObject,QProcess,QTimer,Qt
from .router import ASSETS

RATE = 48000


def samples(name):
    if name in ('rise','glide'):
        with wave.open(str(ASSETS/'audio'/(name+'.wav'))) as file:
            if file.getparams()[:3] != (2,2,RATE):
                raise ValueError('Unsupported cue')
            return file.readframes(file.getnframes())
    pitch = {'send':523,'done':784,'file':659}[name]
    data = array('h')
    for n in range(7680):
        t = n/RATE
        v = int(3900*sin(pi*t/.16)**2*exp(-18*t)*sin(2*pi*pitch*t))
        data.extend((v,v))
    return data.tobytes()


class Voice(QProcess):
    def __init__(self,parent,player,pcm,volume):
        super().__init__(parent)
        self.pcm = pcm
        self.pos = 0
        self.timer = QTimer(self,interval=20,timerType=Qt.PreciseTimer)
        self.timer.timeout.connect(self.feed)
        self.started.connect(self.begin)
        self.finished.connect(self.deleteLater)
        self.errorOccurred.connect(self.failed)
        # PulseAudio volume units are cubic. The UI slider specifies linear PCM gain.
        self.start(player,['--raw','--format=s16le','--rate=48000','--channels=2',
                           '--latency-msec=45','--volume='+str(round(65536*(volume/100)**(1/3)))])

    def failed(self,error):
        self.timer.stop()
        if self.state()!=QProcess.NotRunning:
            self.kill()
        else:
            self.deleteLater()

    def begin(self):
        self.start_time=monotonic()
        self.timer.start()
        self.feed()

    def feed(self):
        if self.bytesToWrite()>15360:
            return
        # Keep a small queue, compensate for late GUI timer delivery.
        target = (int((monotonic()-self.start_time)*50)+3)*3840
        if target<=self.pos:
            return
        block = self.pcm[self.pos:min(target,self.pos+15360)]
        if not block:
            self.timer.stop()
            self.closeWriteChannel()
            return
        self.write(block)
        self.pos += len(block)

    def soften(self):
        if not self.timer.isActive():
            if self.state()==QProcess.Starting:
                self.kill()
            return
        self.timer.stop()
        tail = array('h',self.pcm[self.pos:self.pos+11520])
        for i,v in enumerate(tail):
            tail[i] = round(v*(1-i/len(tail)))
        self.write(tail.tobytes())
        self.closeWriteChannel()


def read_cues():
    cues = {}
    for path in (ASSETS/'kit/events').glob('*.wav'):
        try:
            with wave.open(str(path)) as wav:
                if wav.getparams()[:3]==(2,2,RATE) and wav.getnframes()<=RATE*5:
                    cues[path.stem] = wav.readframes(wav.getnframes())
        except (OSError,wave.Error,EOFError):
            continue
    return cues


class Sound(QObject):
    def __init__(self,parent):
        super().__init__(parent)
        self.closed=False
        self.player = shutil.which('paplay')
        self.cues = read_cues()

    def play(self,name,volume):
        if self.closed or sum(v.state()!=QProcess.NotRunning for v in self.findChildren(Voice))>=3:
            return
        if self.player and volume>0 and name in self.cues:
            try:
                # Preserve the established startup level independently of UI clicks.
                gain = min(100,volume)
                if name=='arrival':
                    gain = 100*(gain/100)**3
                Voice(self,self.player,self.cues[name],gain)
            except (OSError,ValueError,wave.Error,EOFError):
                return

    def stop(self):
        for voice in self.findChildren(Voice):
            voice.soften()

    def shutdown(self):
        self.closed=True
        for voice in self.findChildren(Voice):
            voice.timer.stop()
            if voice.state()!=QProcess.NotRunning:
                voice.kill()
                voice.waitForFinished(200)
