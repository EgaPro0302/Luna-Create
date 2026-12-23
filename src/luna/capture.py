"""Thread-safe, application-scoped ScreenCast client."""
from collections import deque
import json
from pathlib import Path
import subprocess
from threading import Condition, Event, Thread
from time import monotonic


class ScreenCaptureManager:
    def __init__(self, access):
        self.access = access
        self.condition = Condition()
        self.frames = deque(maxlen=5)
        self.previous = None
        self.worker = None
        self.stop_event = Event()
        self.state = 'Не подключено'
        self.error = ''
        self.closed = False

    def start(self, retry=False):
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
            self.worker = Thread(target=self._run, args=(self.stop_event, self.worker), daemon=True)
            self.worker.start()

    def stop(self, revoke=False, shutdown=False):
        with self.condition:
            self.closed |= shutdown
            self.stop_event.set()
            self.frames.clear()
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
            worker.join()

    def reconnect(self):
        self.stop()
        self.start(retry=True)

    def _run(self, stop, previous):
        if previous:
            previous.join()
        if stop.is_set():
            return
        prefs = self.access.settings()
        remember = prefs.value('screen', True, type=bool)
        eco = prefs.value('eco', False, type=bool)
        options = dict(remember=remember, restore=prefs.value('restore', '') if remember else '',
                       fps=1 if eco else max(1, min(8, prefs.value('fps', 2, type=int))),
                       width=640 if eco else max(480, min(1024, prefs.value('width', 1024, type=int))))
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
                    self.frames.clear()
                    self.previous = None
                    self.state = 'Ошибка'
                    self.error = str(exc) if isinstance(exc, RuntimeError) else 'Сбой захвата экрана.'
                    self.condition.notify_all()

    def _read(self, pipe, stop, prefs):
        while line := pipe.readline(4096):
            event = json.loads(line)
            data = None
            if 'size' in event:
                if not 0 < event['size'] <= 3*1024**2:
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
                    if event['persistent'] and prefs.value('screen', True, type=bool):
                        if event['token']:
                            prefs.setValue('restore', event['token'])
                        else:
                            prefs.remove('restore')
                        prefs.sync()
                elif data:
                    self.frames.append((monotonic(), data))
                    self.state = 'Активно'
                self.condition.notify_all()
        raise RuntimeError('Поток экрана завершён.')

    def collect(self, count, cancelled):
        if count not in (1, 2, 3):
            raise ValueError('Допустимо от одного до трёх кадров.')
        with self.condition:
            self.start()
            stop = self.stop_event
            deadline = monotonic()+110
            result = [self.previous] if count == 2 and self.previous else []
            after = monotonic()
            while True:
                if stop.is_set():
                    raise InterruptedError
                if cancelled():
                    if not self.frames:
                        self.stop()
                    raise InterruptedError
                if self.error:
                    raise ValueError(self.error)
                if self.frames and self.frames[-1][0] >= after:
                    latest = self.frames[-1]
                    result.append(latest)
                    if len(result) == count:
                        self.previous = latest
                        return [frame for _, frame in result]
                    after = latest[0]+.8
                    deadline = min(deadline, monotonic()+6)
                if monotonic() > deadline:
                    self.stop()
                    raise ValueError('Нет свежего кадра KDE.')
                self.condition.wait(.1)
