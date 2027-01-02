"""User-directed KWin focus and allowlisted one-shot portal input."""
from contextlib import contextmanager
import json
import os
import re
import unicodedata
from pathlib import Path
import subprocess
from threading import Event, Lock
import select
import time


class SwitchNotSent(ValueError):
    """Focus request rejected before dispatch."""


class WindowManager:
    def __init__(self):
        self.lock = Lock()
        self.worker = None
        self.watcher = None
        self.transition = None

    def track(self,enabled):
        # Called from the GUI thread. Ignore stale signals after revocation.
        from PySide6.QtCore import QProcess
        if self.watcher and not enabled:
            child,self.watcher=self.watcher,None
            self.transition=None
            child.closeWriteChannel()
            child.waitForFinished(3000)
        if enabled and not self.watcher:
            child=self.watcher=QProcess()
            def receive():
                while self.watcher is child and child.canReadLine():
                    ident,pid=json.loads(bytes(child.readLine()))
                    old=self.transition
                    if not ident:
                        self.transition=None
                    elif not old or old[1]!=(ident,pid):
                        self.transition=(old[1] if old else None,(ident,pid))
            child.readyReadStandardOutput.connect(receive)
            child.finished.connect(lambda *_: self._lost(child))
            child.start('/usr/bin/python3',['-I',str(Path(__file__).with_name('kwin.py')),'--watch'])

    def _lost(self,child):
        if self.watcher is child:
            self.transition=None
            self.watcher=None

    def _close(self):
        worker,self.worker = self.worker,None
        if worker:
            worker.stdin.close()
            worker.stdout.close()
            try:
                worker.wait(.4)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()

    def close(self):
        self.track(False)
        with self.lock:
            self._close()

    def _query(self,target=''):
        # Reuse imports and D-Bus connection only. Every call runs a fresh KWin query.
        with self.lock:
            try:
                if not self.worker or self.worker.poll() is not None:
                    self._close()
                    self.worker = subprocess.Popen(['/usr/bin/python3','-I',str(Path(__file__).with_name('kwin.py')),'--worker'],
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,bufsize=0)
                worker = self.worker
                worker.stdin.write(json.dumps(target).encode()+b'\n')
                data = bytearray()
                deadline = time.monotonic()+9
                while not data.endswith(b'\n'):
                    if not select.select([worker.stdout],[],[],max(0,deadline-time.monotonic()))[0]:
                        raise TimeoutError
                    chunk = worker.stdout.read(65536)
                    if not chunk or len(data)>4*1024**2:
                        raise ValueError
                    data.extend(chunk)
                windows = json.loads(data)
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                self._close()
                raise ValueError('KWin не предоставил список окон. Проверь поддержку сценариев KDE.') from exc
        if isinstance(target,dict) and 'desktop' in target:
            if type(windows) is not bool or target['desktop'] not in (None,windows):
                raise ValueError('KWin не подтвердил состояние рабочего стола.')
            return windows
        for w in windows:
            if w['pid']==os.getpid():
                w['app']='Luna'
            elif w['app'].casefold() in ('code','com.visualstudio.code'):
                w['app']='VS Code'
        return windows

    def show_desktop(self,show=None):
        return self._query(dict(desktop=show))

    def list(self):
        return self._query()

    @staticmethod
    def active(items):
        return next((w for w in items if w['active']),None)

    @staticmethod
    def match(items, name, *, fragment=False):
        key = name.casefold().strip(' «»"?!.,')
        aliases = {'vs code','vscode','visual studio code','code','com.visualstudio.code'}
        def matches(w):
            fields = [w['app'].casefold(),w['resource'].casefold()]
            if key in aliases:
                return any(f in aliases for f in fields)
            return key in fields or any(f.endswith('.'+key) for f in fields)
        found = [w for w in items if matches(w)]
        if not found and key not in aliases:
            found = [w for w in items if key and key==w['id'].casefold()]
        if not found and key not in aliases:
            from .applications import CATALOG, browser_key
            # A caption is page-controlled. Never substitute a page whose title
            # mimics a known application or a KWin id for that application/id.
            reserved=(key in CATALOG or browser_key(key) or
                      re.fullmatch(r'\{?[0-9a-f-]{36}\}?',key))
            if not reserved:
                def normal(value):
                    value=unicodedata.normalize('NFC',value.casefold())
                    return ' '.join(value.replace('ё','е').split())
                needle=normal(key)
                found=[w for w in items if needle and needle==normal(w['title'])]
                if not found and fragment and len(needle)>=3 and any(c.isalpha() for c in needle):
                    found=[w for w in items if needle in normal(w['title'])]
                if fragment and len(found)==1:
                    # Re-evaluate uniqueness and identity after a permission dialog.
                    return dict(found[0],_caption_query=name)
        if len(found)!=1:
            if found:
                raise ValueError('Несколько окон. Укажи идентификатор окна.\n'+WindowManager.format(found))
            raise ValueError('Среди доступных окон KWin не найдено «'+name+'».')
        return found[0]

    @staticmethod
    def format(items,compact=False):
        from .applications import display_name
        lines = []
        for w in items:
            state = 'активно' if w['active'] else 'свёрнуто' if w['minimized'] else 'открыто'
            if w.get('fullscreen'):
                state += ', полный экран'
            line = f"{display_name(w)} · {w['title']} · {state}"
            lines.append(line if compact else line+f" · {w['output']} · {w['id']}")
        return 'Окна KWin\n'+('\n'.join(lines) or 'Нет подходящих окон.')


class DesktopController:
    def __init__(self,engine,windows):
        self.engine, self.windows = engine, windows
        self.previous = None
        self.stop = Event()
        self.busy = ''

    def revoke(self):
        self.stop.set()
        self.previous = None
        self.engine.access.settings().setValue('control',False)
        if isinstance(self.windows,WindowManager):
            self.windows.track(False)

    @contextmanager
    def action(self, title, cancelled, *, confirm=False, app='*', categories=()):
        self.stop.clear()
        generation=self.engine.access.generation
        controlled=self.engine.access.settings().value('control',False,type=bool)
        def check():
            if generation!=self.engine.access.generation or (controlled and not self.engine.access.settings().value('control',False,type=bool)):
                raise InterruptedError
            if cancelled() or self.stop.is_set() or self.engine.access.preset in ('deny','read'):
                raise InterruptedError
        e = self.engine
        if e.access.preset in ('deny','read'):
            raise ValueError('Управление запрещено в настройках доступа.')
        decision=getattr(e.access,'decision',None)
        def allowed(consume):
            grants={}
            if decision:
                for category in ('control',*categories):
                    grants[category]=decision(category,app,task=getattr(e,'request_id',''),consume=consume)
                    if grants[category] is False:
                        raise ValueError('Управление запрещено в матрице прав · '+category)
            return grants.get('control') is True
        granted=allowed(False)
        if (confirm or not (controlled or granted)) and not e.approve(
                'Управление компьютером',title,'Разрешить одно действие? Захват экрана и файлы имеют отдельные разрешения.'):
            raise ValueError('Управление не разрешено.')
        check()
        self.busy = title
        status = 'Не завершено'
        try:
            # Give Qt time to display the stop control before the focus changes.
            self.stop.wait(.35)
            check()
            allowed(True)
            check()
            yield check
            check()
            status = 'Запрос обработан'
        finally:
            self.busy = ''
            e.access.record('Управление','Подтверждённая команда' if confirm else title.split(' · ')[0],status)

    def launch(self,name,cancelled):
        from PySide6.QtCore import QProcess
        from .applications import CATALOG,installed,profile_picker,display_name,ProfileRequired
        from .catalog import entries,verified,launch_args
        item = entries().get(name[8:]) if name.startswith('desktop:') else None
        if item and not verified(item):
            raise ValueError('Этот ярлык не проверен. Открой приложение вручную через меню KDE.')
        if item:
            name = item.path.stem
        elif name not in CATALOG:
            raise ValueError('Приложение не разрешено.')

        def matches():
            if item:
                keys = {key.casefold() for key in item.names}
                return [w for w in self.windows.list()
                        if w['app'].casefold() in keys or w.get('resource','').casefold() in keys]
            return [w for w in self.windows.list()
                    if w['app'].casefold() in (name,'org.kde.'+name,'org.mozilla.'+name)
                    or name=='code' and w['app']=='VS Code'
                    or w.get('resource','').casefold()==name]

        if not self.engine.access or self.engine.access.preset in ('deny','read'):
            raise ValueError('Управление запрещено в настройках доступа.')
        from .applications import FLATPAK
        app=next((k for k,v in FLATPAK.items() if v==name),name)
        categories=('browser',) if app in FLATPAK else ()
        decision=getattr(self.engine.access,'decision',None)
        if decision and any(decision(c,app,task=getattr(self.engine,'request_id','')) is False
                            for c in ('control',*categories)):
            raise ValueError('Управление запрещено в матрице прав.')
        existing = matches()
        if len(existing)>1:
            raise ValueError('Открыто несколько окон. Уточни заголовок окна.')
        if existing:
            self.activate(existing[0],cancelled,app=app,categories=categories)
            if profile_picker(existing[0]):
                raise ProfileRequired('Открыт выбор профиля Firefox. Выбери профиль и скажи «Проверь запуск».')
            return 'Активно · '+display_name(existing[0])
        if not item and not installed(name):
            raise ValueError('Приложение не установлено в системном каталоге.')
        with self.action('Запуск · '+name,cancelled,confirm=bool(item and item.installation=='user'),app=app,categories=categories) as check:
            check()
            if item:
                program,args=launch_args(item)
                check()
                self.engine.effect_requested=True
                started,_ = QProcess.startDetached(program,args)
            else:
                self.engine.effect_requested=True
                started,_ = QProcess.startDetached('/usr/bin/'+name,[])
            if not started:
                raise ValueError('Не удалось запустить приложение.')
            for _ in range(30):
                check()
                opened=matches()
                if len(opened)==1:
                    window=opened[0]
                    if profile_picker(window):
                        self.record_target(window)
                        raise ProfileRequired('Открыт выбор профиля Firefox. Выбери профиль и скажи «Проверь запуск».')
                    # A process or a background browser window is not a focused browser.
                    if window.get('active') or 'browser' not in categories:
                        self.record_target(window)
                        return 'Окно открыто · '+display_name(window)
                self.stop.wait(.15)
            raise ValueError('Запуск запрошен. KWin не подтвердил единственное окно и нужный фокус.')

    def record_target(self,w):
        from .applications import window_app
        scope=getattr(self.engine,'screen_scope',None)
        if (not scope or not getattr(self.engine,'dialogue',None) or not w.get('id')
                or not w.get('pid') or w['pid']==os.getpid() or w['app']=='Luna'):
            return
        state=self.engine.dialogue.state(scope)
        seen=state.get('window_history',[])
        item=(w['id'],w['pid'],window_app(w),self.engine.access.generation)
        state['window_history']=[item]+[ref for ref in seen if ref[0]!=item[0]][:11]

    def change_window(self,target,operation,cancelled):
        from .applications import window_browser,window_app,display_name
        labels={'minimize':'Свернуть','restore':'Восстановить','maximize':'Развернуть'}
        if (operation not in labels or not target.get('pid') or target['pid']==os.getpid()
                or target['app']=='Luna'):
            raise ValueError('Нужно другое окно приложения.')
        def identity(w):
            return w['id'],w['pid'],window_app(w)
        ref=identity(target)
        def current(items):
            return next((w for w in items if identity(w)==ref),None)
        def done(w):
            if operation=='minimize':
                return w['minimized']
            return (not w['minimized'] and w['active'] and
                    (operation!='maximize' or w.get('maximized')))
        before=self.windows.active(self.windows.list()) or {}
        categories=('browser',) if window_browser(target) else ()
        with self.action(labels[operation]+' · '+display_name(target),cancelled,
                         app=ref[2],categories=categories) as check:
            items=self.windows.list()
            active=self.windows.active(items) or {}
            fresh=current(items)
            if not fresh or active.get('id')!=before.get('id'):
                raise ValueError('Окно или фокус изменились. Уточни цель.')
            if not done(fresh):
                check()
                self.engine.effect_requested=True
                self.windows._query(dict(focus=ref[0],pid=ref[1],before=active.get('id',''),action=operation))
                for _ in range(12):
                    check()
                    fresh=current(self.windows.list())
                    if not fresh or done(fresh):
                        break
                    self.stop.wait(.1)
            if not fresh or not done(fresh):
                self.engine.outcome='unknown'
                return 'KWin не подтвердил состояние окна. Повтора не было.'
            self.record_target(fresh)
            self.engine.outcome='ok'
            return display_name(fresh)+' · '+{'minimize':'свёрнуто','restore':'восстановлено',
                                               'maximize':'развёрнуто'}[operation]

    def activate(self,target,cancelled,back=False,*,app=None,categories=()):
        from .applications import window_browser
        if key:=window_browser(target):
            app=key
            if 'browser' not in categories:
                categories=(*categories,'browser')
        before = self.windows.active(self.windows.list())
        with self.action('Переключение · '+target['app'],cancelled,app=app or target['app'],categories=categories) as check:
            check()
            if not before or not target.get('pid'):
                raise ValueError('Не могу подтвердить фокус или процесс. Выбери окно вручную.')
            caption=target.get('_caption_query')
            if caption:
                items=self.windows.list()
                fresh=self.windows.match(items,caption,fragment=True)
                if (any(fresh[k]!=target[k] for k in ('id','pid','app','title')) or
                        (self.windows.active(items) or {}).get('id')!=before['id']):
                    raise ValueError('Окно или фокус изменились. Уточни окно заново.')
                check()
            self.engine.effect_requested=True
            payload=dict(focus=target['id'],pid=target['pid'],before=before['id'])
            if target.get('minimized'):
                payload['action']='restore'
            self.windows._query(payload)
            for _ in range(10):
                check()
                current = self.windows.active(self.windows.list())
                if current and current['id']==target['id'] and current['pid']==target['pid']:
                    if caption and current['title']!=target['title']:
                        raise ValueError('После переключения заголовок изменился. Проверь окно.')
                    self.record_target(current)
                    if back:
                        self.previous = None
                    elif not before or before['id']!=target['id']:
                        self.remember_window(before)
                    return
                self.stop.wait(.1)
            raise ValueError('KWin не подтвердил переключение. Выбери окно вручную.')

    def preceding(self,cancelled):
        access=self.engine.access
        def permitted():
            return access.preset not in ('deny','read') and access.settings().value('control',False,type=bool)
        if not permitted():
            self.engine.outcome='unavailable'
            return 'Для истории KWin включи «Управление компьютером» в настройках доступа.'
        pair=self.windows.transition
        if not pair or not pair[0] or pair[1][1]!=os.getpid() or pair[0][1]==os.getpid():
            self.engine.outcome='waiting'
            return 'Нет надёжной истории KWin. В какое приложение переключиться?'
        with self.action('Предыдущее окно',cancelled) as check:
            items=self.windows.list()
            def identity(w):
                return (w['id'],w['pid']) if w else None
            target=next((w for w in items if identity(w)==pair[0] and w.get('eligible')),None)
            if (not target or identity(self.windows.active(items))!=pair[1]
                    or self.windows.transition!=pair or not permitted()):
                self.engine.outcome='waiting'
                return 'Окно закрыто или фокус изменился. Какое приложение выбрать?'
            check()
            self.engine.outcome='unknown'
            self.engine.effect_requested=True
            self.windows._query(dict(focus=pair[0][0],pid=pair[0][1],before=pair[1][0]))
            for _ in range(8):
                check()
                active=identity(self.windows.active(self.windows.list()))
                if active==pair[0]:
                    self.engine.outcome='ok'
                    return 'Активно · '+target['app']
                if active!=pair[1]:
                    break
                self.stop.wait(.08)
            return 'KWin не подтвердил переключение. Повтора не было.'

    def remember_window(self,window):
        self.previous = None if not window else (
            getattr(self.engine,'screen_scope',None),self.engine.access.generation,
            window['id'],window['pid'],window['app'])

    def back(self,cancelled):
        previous = self.previous
        scope = getattr(self.engine,'screen_scope',None)
        if not previous or previous[:2]!=(scope,self.engine.access.generation):
            raise ValueError('Нет предыдущего окна для возврата в этом диалоге.')
        target = next((w for w in self.windows.list()
                       if (w['id'],w['pid'],w['app'])==previous[2:]),None)
        if not target:
            self.previous = None
            raise ValueError('Нет подтверждения предыдущего окна. Выбери окно заново.')
        self.activate(target,cancelled,True)
        return 'Возврат · '+target['app']

    def close_window(self,target,cancelled):
        if not target or target.get('pid')==os.getpid() or target['app']=='Luna':
            raise ValueError('Укажи другое окно по названию или идентификатору KWin.')
        title = 'Закрыть окно '+target['app']+' · '+target['title'][:120]+'? Несохранённые изменения могут быть потеряны.'
        from .applications import window_browser,window_app
        with self.action(title,cancelled,confirm=True,app=window_app(target),
                         categories=('browser',) if window_browser(target) else ()) as check:
            current = self.windows.match(self.windows.list(),target['id'])
            if any(current[k]!=target[k] for k in ('pid','id','app','title')):
                raise ValueError('Окно изменилось. Закрытие отменено.')
            check()
            self.engine.effect_requested=True
            self.windows._query({'close':target['id'],'pid':target['pid']})
            for _ in range(12):
                check()
                if not any(w['id']==target['id'] for w in self.windows.list()):
                    return 'Окно закрыто · '+target['app']
                self.stop.wait(.15)
            raise ValueError('Окно осталось открытым. Проверь запрос на сохранение. Принудительного закрытия не было.')

    def previous_tab(self,items,cancelled):
        browsers = [w for w in items if w['resource'].casefold() in ('firefox','chromium','google-chrome')]
        current = self.windows.active(browsers)
        if not current and len(browsers)!=1:
            raise ValueError('Нужен один браузер или активное окно браузера. Уточни окно.')
        target = current or browsers[0]
        if not current:
            self.activate(target,cancelled)
        return self.remote('previous-tab',cancelled,target)

    def cycle(self,reverse,cancelled,expected):
        sent = False
        try:
            with self.action('Переключение окон KWin',cancelled) as check:
                items = self.windows.list()
                before = self.windows.active(items)
                if not before or expected and before['id']!=expected:
                    raise SwitchNotSent('Фокус изменился. Повтори запрос.')
                choices = [w for w in items if not w['active'] and w.get('eligible')]
                if not choices:
                    raise SwitchNotSent('Других развёрнутых окон на этом рабочем столе нет.')
                target = (min if reverse else max)(choices,key=lambda w:w['stack'])
                check()
                sent = True
                self.engine.effect_requested=True
                self.windows._query(dict(focus=target['id'],pid=target['pid'],before=before['id']))
                for _ in range(10):
                    check()
                    current = self.windows.active(self.windows.list())
                    if current and current['id']==target['id'] and current['pid']==target['pid']:
                        self.remember_window(before)
                        return current
                    self.stop.wait(.1)
                raise ValueError('KWin не подтвердил смену окна.')
        except ValueError as exc:
            if not sent:
                raise SwitchNotSent(str(exc)) from exc
            raise

    def remote(self,action,cancelled,target=None,*,expected=None):
        if action in ('alt-tab','alt-shift-tab'):
            current = self.cycle(action=='alt-shift-tab',cancelled,expected)
            return current if expected else 'Активно · '+current['app']
        if action not in ('left','right','up','down') and not (target and action=='previous-tab'):
            raise ValueError('Недопустимое действие.')
        with self.action('RemoteDesktop · '+action,cancelled,app=target['resource'] if target else '*',
                         categories=('browser',) if target else ()) as check:
            check()
            command = ['/usr/bin/python3','-I',str(Path(__file__).with_name('portal.py')),action]
            if target:
                command.append(target['id'])
            self.engine.effect_requested=True
            with subprocess.Popen(command,
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as process:
                try:
                    deadline = time.monotonic()+105
                    while process.poll() is None:
                        check()
                        if time.monotonic()>deadline:
                            raise ValueError('Время ожидания RemoteDesktop истекло.')
                        self.stop.wait(.05)
                    result = json.loads(process.stdout.readline() or b'{}')
                    if not result.get('done'):
                        raise ValueError(result.get('error','RemoteDesktop недоступен.'))
                finally:
                    process.stdin.close()
                    try:
                        process.wait(3)
                    except subprocess.TimeoutExpired:
                        process.kill()
            check()
            if target:
                self.stop.wait(.35)
                check()
                after = self.windows.active(self.windows.list())
                if not after or after['id']!=target['id'] or after['title']==target['title']:
                    raise ValueError('Смена вкладки не подтверждена. Повторно клавиши не отправляла.')
                return 'Заголовок браузера изменился · '+after['title'][:120]
            self.engine.outcome='sent'
            return 'Команда перемещения указателя передана KDE.'

    def open_code(self,path,unchanged,cancelled):
        from PySide6.QtCore import QProcess
        with self.action('Открыть в VS Code · '+path.name,cancelled,app='code') as check:
            def matching():
                return [w for w in self.windows.list() if w['app']=='VS Code'
                        and w['active'] and w['title'].split(' - ',1)[0].strip('● ')==path.name]
            check()
            unchanged()
            self.engine.effect_requested=True
            started,_ = QProcess.startDetached('/usr/bin/code',['--reuse-window',str(path)])
            if not started:
                raise ValueError('Не удалось передать файл VS Code.')
            for _ in range(40):
                check()
                unchanged()
                if matching():
                    return
                self.stop.wait(.2)
            raise ValueError('VS Code получил запрос. KWin не подтвердил имя файла в активном окне.')
