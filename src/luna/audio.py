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


# MPRIS. Never fall back to another player after a session disappears.
def _bus(*args,system=False):
    import json
    import subprocess
    try:
        data = subprocess.check_output(
            ['/usr/bin/busctl','--system' if system else '--user','--json=short','--timeout=2s',*args],
            stderr=subprocess.DEVNULL,timeout=2.5)
        return json.loads(data)['data'] if data else None
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        raise ValueError('Нет ответа D-Bus от плеера. Проверь медиасессию.') from exc


BUS = ('org.freedesktop.DBus','/org/freedesktop/DBus','org.freedesktop.DBus')
PLAYER = ('/org/mpris/MediaPlayer2','org.mpris.MediaPlayer2.Player')


def players():
    import re
    names, = _bus('call',*BUS,'ListNames')
    return {name:_bus('call',*BUS,'GetNameOwner','s',name)[0]
            for name in names if re.fullmatch(r'org\.mpris\.MediaPlayer2\.[\w.\-]+',name,re.ASCII)}


def player_choice(engine,state,index,cancelled):
    """Continue the exact pending request. Never select by current bus order."""
    engine.outcome='waiting'
    pending=state.pop('player_choices',None)
    if not pending or pending[2]!=engine.access.generation or monotonic()>pending[3]:
        return 'Выбор плеера устарел. Повтори команду для плеера.'
    choices,command=pending[:2]
    if not 1<=index<=len(choices):
        state['player_choices']=pending
        return f'Укажи номер плеера от 1 до {len(choices)}.'
    selected=choices[index-1]
    return control_player(engine,state,command,cancelled,selected=selected)


def control_player(engine,state,command,cancelled,*,selected=None):
    """Use the unique bus owner for both the effect and the independent read."""
    engine.outcome='unavailable'
    if command not in ('lower','raise','pause','play'):
        return 'Для этого действия нужен другой инструмент.'
    if cancelled():
        raise InterruptedError
    state.pop('player_choices',None)
    sessions=players()
    if not sessions:
        return 'Нет активных медиасессий MPRIS. Открой плеер.'
    if selected or 'mpris' in state:
        name,owner = selected or state['mpris']
        if sessions.get(name)!=owner:
            state.pop('mpris',None)
            return 'Предыдущий плеер отключён. Уточни источник.'
    elif len(sessions)==1:
        name,owner = next(iter(sessions.items()))
    else:
        engine.outcome='waiting'
        choices=tuple(sorted(sessions.items()))[:20]
        state['player_choices']=(choices,command,engine.access.generation,monotonic()+90)
        return ('Какой плеер выбрать? Скажи «Плеер 2» с нужным номером.\n'+
                '\n'.join(f'{i}. {name.split(".",3)[3]}' for i,(name,_) in enumerate(choices,1)))
    app = name.split('.')[3]
    def get(key):
        return _bus('get-property',owner,*PLAYER,key)
    with engine.desktop.controller.action('Плеер · '+app,cancelled,app=app,categories=('media',)) as check:
        volume = command in ('lower','raise')
        key = 'Volume' if volume else 'PlaybackStatus'
        before = get(key)
        expected = (max(0.,min(1.,before+(.1 if command=='raise' else -.1))) if volume
                    else 'Paused' if command=='pause' else 'Playing')
        if players().get(name)!=owner:
            return 'Плеер изменился. Уточни источник.'
        check()
        if expected!=before:
            engine.effect_requested=True
            if volume:
                _bus('set-property',owner,*PLAYER,key,'d',str(expected))
            else:
                _bus('call',owner,*PLAYER,'Pause' if command=='pause' else 'Play')
        check()
        after = get(key)
        if (abs(after-expected)>.005 if volume else after!=expected) or players().get(name)!=owner:
            return 'Плеер не подтвердил изменение. Повтора не было.'
        state['mpris']=(name,owner)
        engine.outcome='ok'
        return (f'Громкость · {round(after*100)}%' if volume else
                'Пауза.' if command=='pause' else 'Плеер подтвердил воспроизведение.')
