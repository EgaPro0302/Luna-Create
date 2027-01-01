"""Thread-safe, application-scoped ScreenCast client."""
from collections import deque
import json
from pathlib import Path
import subprocess
from threading import Condition, Event, Thread
from time import monotonic


class Frame(bytes):
    """One decoded sample. The image buffer remains compatible with Qt."""
    def __new__(cls,data,seq,sampled,source,resolution,session):
        frame = super().__new__(cls,data)
        frame.seq,frame.sampled,frame.source = seq,sampled,source
        frame.resolution,frame.session = resolution,session
        frame.received = monotonic()
        frame._decoded = None
        frame.stage = 'Декодирован'
        return frame

    @property
    def fresh(self):
        return not self.session.is_set() and 0<=monotonic()-self.sampled<=3


def decoded(data):
    # QImage's implicit sharing lets the caller mutate its own copy safely.
    from PySide6.QtGui import QImage
    cached = getattr(data,'_decoded',None)
    return QImage(cached) if cached is not None else QImage.fromData(data)


class ScreenCaptureManager:
    @property
    def status_text(self):
        with self.condition:
            state = self.state
            frame = self.frames[-1][1] if self.frames else None
            if state=='Активно':
                if not isinstance(frame,Frame) or frame.session is not self.stop_event or frame.session.is_set():
                    state = 'Нет подтверждённого кадра'
                else:
                    age = monotonic()-frame.sampled
                    state = ('Активно' if 0<=age<=3 else 'Актуальность не подтверждена')
                    state += f' · кадр №{frame.seq} · {age:.1f} с назад'
            return ' · '.join(filter(None,(state,self.source_name,self.error)))

    def __init__(self, access):
        self.access = access
        self.condition = Condition()
        self.generation = 0
        self.sequence = 0
        self.frames = deque(maxlen=5)
        self.previous = None
        self.worker = None
        self.stop_event = Event()
        self.state = 'Не подключено'
        self.error = ''
        self.closed = False
        self.source = 0
        self.geometry = None
        self.commands = None
        self.pressure = False
        self.analysis = None

    def signal(self,command):
        with self.condition:
            if self.commands and not self.stop_event.is_set():
                try:
                    self.commands.write(command)
                    self.commands.flush()
                except (OSError,ValueError):
                    pass

    def set_pressure(self,pressure):
        if pressure!=self.pressure:
            self.pressure = pressure
            self.signal(b'-' if pressure else b'+')

    @property
    def source_name(self):
        return {1:'Монитор', 2:'Окно'}.get(self.source, 'Источник не определён')

    def start(self, retry=False, choose=False):
        if self.access.decision('screen','luna') is False:
            raise ValueError('Просмотр экрана запрещён в настройках доступа.')
        with self.condition:
            if self.closed:
                raise InterruptedError
            if self.worker and self.worker.is_alive() and not self.stop_event.is_set():
                return
            if self.error and not retry:
                raise ValueError(self.error+' Нажми «Подключиться снова» в настройках экрана.')
            self.error = ''
            self.state = 'Подключение'
            self.stop_event = Event()
            self.generation += 1
            self.worker = Thread(target=self._run, args=(self.stop_event, self.worker, choose), daemon=True)
            self.worker.start()

    def stop(self, revoke=False, shutdown=False):
        with self.condition:
            self.closed |= shutdown
            self.stop_event.set()
            self.commands = self.analysis = None
            self.frames.clear()
            self.source = 0
            self.geometry = None
            self.previous = None
            self.state = 'Остановлено'
            self.error = ''
            if revoke:
                settings = self.access.settings()
                settings.remove('restore')
                settings.setValue('screen', False)
                settings.sync()
            self.condition.notify_all()
            worker = self.worker
        if shutdown and worker:
            worker.join(5)

    def reconnect(self,choose=False):
        self.stop()
        self.start(retry=True,choose=choose)

    def _run(self, stop, previous, choose=False):
        if previous:
            previous.join(5)
            if previous.is_alive():
                with self.condition:
                    if not stop.is_set():
                        self.error='Предыдущая сессия не завершилась.'
                        self.state='Ошибка'
                        stop.set()
                        self.condition.notify_all()
                return
        if stop.is_set():
            return
        prefs = self.access.settings()
        remember = prefs.value('screen', True, type=bool)
        eco = prefs.value('eco', False, type=bool)
        source = 2 if prefs.value('source',1,type=int)==2 else 1
        restore = not choose and remember and prefs.value('restoreSource',1,type=int)==source
        options = dict(remember=remember, source=source, restore=prefs.value('restore', '') if restore else '',
                       fps=1 if eco else max(1, min(8, prefs.value('fps', 2, type=int))),
                       width=640 if eco else max(480, min(1920, prefs.value('width', 1920, type=int))))
        try:
            with subprocess.Popen(['/usr/bin/python3', '-I', str(Path(__file__).with_name('portal.py'))],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
                def cancel():
                    while process.poll() is None:
                        if stop.wait(.1):
                            process.stdin.close()
                            try:
                                process.wait(3)
                            except subprocess.TimeoutExpired:
                                process.kill()
                            return

                process.stdin.write(json.dumps(options).encode()+b'\n')
                process.stdin.flush()
                with self.condition:
                    if not stop.is_set():
                        self.commands = process.stdin
                        if self.pressure:
                            self.signal(b'-')
                watcher = Thread(target=cancel, daemon=True)
                watcher.start()
                try:
                    self._read(process.stdout, stop, prefs)
                finally:
                    process.stdin.close()
                    try:
                        process.wait(3)
                    except subprocess.TimeoutExpired:
                        process.kill()
                    watcher.join()
        except Exception as exc:
            with self.condition:
                if not stop.is_set():
                    self.commands = self.analysis = None
                    self.source = 0
                    self.geometry = None
                    self.frames.clear()
                    self.previous = None
                    stop.set()
                    self.state = 'Ошибка'
                    self.error = str(exc) if isinstance(exc, RuntimeError) else 'Сбой захвата экрана.'
                    self.condition.notify_all()

    def _read(self, pipe, stop, prefs):
        while line := pipe.readline(4096):
            event = json.loads(line)
            data = None
            if 'size' in event:
                if not 0 < event['size'] <= 9*1024**2:
                    raise RuntimeError('Слишком большой кадр.')
                data = pipe.read(event['size'])
                if len(data) != event['size']:
                    break
            with self.condition:
                if stop.is_set():
                    return
                if 'error' in event:
                    raise RuntimeError(event['error'])
                if 'waiting' in event:
                    self.state = 'Ожидание разрешения'
                elif 'token' in event:
                    self.state = 'Подключение'
                    self.source = event.get('source', 0)
                    if event.get('position') and event.get('size_hint'):
                        self.geometry = (*event['position'], *event['size_hint'])
                    if event['persistent'] and prefs.value('screen', True, type=bool):
                        if event['token']:
                            prefs.setValue('restore', event['token'])
                            prefs.setValue('restoreSource', self.source or 1)
                        else:
                            prefs.remove('restore')
                        prefs.sync()
                elif 'sampled' in event:
                    from PySide6.QtGui import QImage
                    sampled = event['sampled']
                    if not 0<=monotonic()-sampled<=3:
                        continue
                    if event.get('same'):
                        if not self.frames:
                            raise RuntimeError('Нет исходного кадра для повтора.')
                        data = self.frames[-1][1]
                        if not isinstance(data,Frame):
                            raise RuntimeError('Нет подтверждённого исходного кадра.')
                        size = data.resolution
                        image = data._decoded
                    else:
                        self.state = 'Получен кадр'
                        import struct
                        if not data or len(data)<24 or not data.startswith(b'\x89PNG\r\n\x1a\n'):
                            raise RuntimeError('Кадр повреждён.')
                        width,height=struct.unpack('>II',data[16:24])
                        if max(width,height)>8192 or width*height>4096*2160:
                            raise RuntimeError('Слишком большое разрешение кадра.')
                        image = QImage.fromData(data,'PNG')
                        if image.isNull():
                            raise RuntimeError('Кадр повреждён.')
                        size = image.width(),image.height()
                    self.sequence += 1
                    sample = Frame(data,self.sequence,sampled,self.source,size,stop)
                    sample.generation = self.generation
                    sample._decoded = image
                    # Retain decoded buffers for the newest pair only. Older
                    # samples remain usable from their original PNG bytes.
                    if len(self.frames)>=2 and isinstance(self.frames[-2][1],Frame):
                        self.frames[-2][1]._decoded = None
                    self.frames.append((sampled,sample))
                    self.state = 'Активно'
                elif event.get('same') and self.frames:
                    # Legacy repeats lack a source timestamp and cannot refresh age.
                    continue
                elif data:
                    self.frames.append((monotonic(), data))
                    self.state = 'Получен кадр'
                self.condition.notify_all()
        raise RuntimeError('Поток экрана завершён.')

    def collect(self, count, cancelled, *, expected_session=None):
        if self.access.decision('screen','luna') is False:
            self.stop()
            raise ValueError('Просмотр экрана запрещён в настройках доступа.')
        if count not in (1, 2, 3):
            raise ValueError('Допустимо от одного до трёх кадров.')
        with self.condition:
            if expected_session is None:
                self.start()
            elif (self.stop_event is not expected_session or expected_session.is_set()
                  or self.state!='Активно' or not self.worker or not self.worker.is_alive()
                  or self.access.preset=='deny'):
                raise InterruptedError
            stop = self.stop_event
            deadline = monotonic()+110
            result = [self.previous] if count == 2 and self.previous else []
            after = monotonic()
            self.signal(b"!")
            while True:
                if self.error:
                    raise ValueError(self.error)
                if stop.is_set():
                    raise InterruptedError
                if cancelled():
                    if not self.frames:
                        self.stop()
                    raise InterruptedError
                if self.frames and self.frames[-1][0] >= after:
                    latest = self.frames[-1]
                    if isinstance(latest[1],bytes) and not isinstance(latest[1],Frame):
                        raise ValueError('Нет метки времени источника.')
                    if isinstance(latest[1],Frame):
                        if not latest[1].fresh:
                            after = monotonic()
                            continue
                        latest[1].stage = 'Актуален'
                    result.append(latest)
                    if len(result) == count:
                        self.previous = latest
                        return [frame for _, frame in result]
                    after = latest[0]+.8
                    self.signal(b"!")
                    deadline = min(deadline, monotonic()+6)
                if monotonic() > deadline:
                    self.stop()
                    raise ValueError('Нет свежего кадра KDE.')
                self.condition.wait(.1)
