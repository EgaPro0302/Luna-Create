"""Deterministic desktop requests. Model output never dispatches actions."""
import re
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from .inventory import DesktopInventory
from .metrics import timed
from .windows import WindowManager, DesktopController
from .vision import VisionEngine


from .applications import FIREFOX,application_command

MODIFIER = r'(?:alt|альт|алт)'
SEP = r'(?:\s*(?:[+＋‑–—-]|плюс)\s*|\s+)'


def shortcut(q):
    match = re.fullmatch(
        r'(?:(?:а |теперь )?(?:нажми|выполни|сделай|прожми|жми|переключись (?:на|через)) '
        r'(?:(?:сочетание|комбинацию) (?:клавиш )?|клавиши )?)?'
        + MODIFIER + r'(?:' + SEP + r'(shift|шифт))?(?:' + SEP + r')?(?:tab|таб|тэб)'
        r'(?:,? пожалуйста)?',q)
    if match:
        return 'alt-shift-tab' if match[1] else 'alt-tab'


def route(question):
    text = re.sub(r'^(?:(?:луна?|luna),? )?(?:пожалуйста,? )?', '', ' '.join(question.split()).strip(' !?.'),flags=re.I)
    q = text.casefold().replace('ё','е')
    if command:=application_command(question):
        return command.kind,command.clarification or command.target
    if action:=shortcut(q):
        return 'remote',action
    if re.fullmatch(r'(?:переключи(?:сь)? (?:на |в )?(?:другое|следующее|предыдущее) окно|смени (?:активное )?окно|переключи окно)',q):
        return 'remote','alt-tab'
    if re.fullmatch(r'(?:переключись (?:на|в)|перейди (?:в|к)|активируй) (?:окно )?'+FIREFOX,q):
        return 'switch','firefox'
    browser = re.fullmatch(r'(?:(?:скажи|покажи|посмотри),? )?(?:что|какая (?:страница|вкладка)|какой сайт|какие вкладки|какие сайты)'
                           r'(?: (?:сейчас|там|у меня|открыт[аоы]?|активна|в|во|на|браузере|окне|вкладке|странице|видно|изображено|написано|происходит|ты видишь))* '
                           +FIREFOX+r'(?: (?:сейчас|у меня|открыт[аоы]?|активна|на экране))*(?: и что (?:на ней |там )?(?:изображено|видно|написано))?',q)
    if browser or re.fullmatch(r'(?:посмотри|опиши|изучи|проанализируй) (?:содержимое |страницу |вкладку |окно |на страницу )?(?:в )?'+FIREFOX,q):
        if 'какие вкладки' in q or 'какие сайты' in q:
            return 'browser_tabs','firefox'
        visual = re.search('изображено|видно|видишь|написано|происходит|опиши|изучи|проанализируй|содержимое',q)
        if visual or not browser or q.startswith('посмотри') and 'открыт' not in q:
            return 'browser_page','firefox'
        return 'browser_title','firefox'
    if re.fullmatch(r'(?:посмотри|покажи|опиши|осмотри)(?: на)? (?:мой )?(?:весь )?рабочий стол(?: целиком| без окон)?',q) and re.search('весь|целиком|без окон',q):
        return 'wallpaper',''
    if q in ('останови управление','отзови управление','прекрати управление','останови управление компьютером'):
        return 'revoke',''
    if q in ('вернись назад','вернись обратно','вернись к предыдущему окну','вернись в предыдущее окно','верни предыдущее окно'):
        return 'back',''
    if q in ('переключись на следующее окно','перейди к следующему окну','переключись на следующее окно через alt+tab'):
        return 'remote','alt-tab'
    if re.fullmatch(r'(?:посмотри,? )?что (?:у меня )?(?:сейчас )?открыто',q):
        return 'windows',''
    if re.fullmatch(r'какое (?:приложение|окно) (?:сейчас )?открыто',q):
        return 'active',''
    pointer = re.fullmatch(r'(?:сдвинь|перемести) (?:курсор|указатель|мышь) (влево|вправо|вверх|вниз)',q)
    if q in ('открой предыдущую вкладку','переключись на предыдущую вкладку'):
        return 'previous_tab',''
    if q in ('закрой это окно','закрой активное окно'):
        return 'close',''
    if close:=re.fullmatch(r'закрой окно (.+)',text,re.I):
        return 'close',close[1]
    if pointer:
        return 'remote',dict(влево='left',вправо='right',вверх='up',вниз='down')[pointer[1]]
    switch = re.fullmatch(r'(?:переключись (?:в|на)|перейди (?:в|к)|активируй) (?:окно )?(.+?)( и (?:расскажи|посмотри|опиши|объясни).*)?',text,re.I)
    if switch and not re.search(r'\b(?:если|когда|не|или)\b',switch[1],re.I):
        return ('inspect' if switch[2] else 'switch'),switch[1]
    if re.search(r'\b(?:прочитай|исправь|сохрани|удали|запиши|переименуй|добавь|перемести)\b',q):
        return None
    if re.match(r'^(?:создай|запиши|прочитай|удали|измени|перенеси|переименуй|исправь|найди файлы со словом)',q):
        return None
    if re.match(r'^(?:какое приложение|какое окно|что) (?:сейчас )?активн',q):
        return 'active',''
    if re.fullmatch(r'(?:как называется|название|заголовок) (?:активное окно|активного окна)',q):
        return 'title',''
    if re.fullmatch(r'(?:(?:покажи|назови|перечисли) )?(?:все (?:файлы|папки)|количество (?:файлов|папок)|сколько (?:файлов|папок))',q):
        return 'inventory',''
    named = re.fullmatch(r'(?:в каком окне (?:открыт[аоы]?|видно|показан[аоы]?)|'
                         r'какое окно содержит|найди окно (?:по заголовку|с заголовком)) (.+)',text,re.I)
    if named:
        return 'named',named[1]
    if re.fullmatch(r'что (?:у меня )?(?:сейчас )?(?:у меня )?открыто (?:у меня )?на (?:экране|мониторе)',q):
        return 'screen_overview',''
    from .desk_query import parse
    spec = parse(q)
    if spec.metadata:
        return 'inventory',''
    if spec.visual:
        return None
    if re.fullmatch(r'(?:покажи|назови) (?:любое )?приложение на рабочем столе',q):
        return 'shortcut',''
    from .screen_detail import visual_request
    if visual_request(q):
        return None
    from .selection import order_question
    if ('файл' in q or 'папк' in q or 'папок' in q) and order_question(q) and not re.search(r'приложени|программ|слева|справа',q):
        return 'inventory',''
    desk = re.search(r'\b(?:рабоч(?:ем|ий)|раб\.?) стол|\bна столе\b',q)
    if desk and re.search(r'\bвсе (?:файлы|папки)\b',q) and 'открыт' not in q:
        return 'inventory',''
    if desk and re.search(r'сколько|количество',q) and re.search('файл|папк|папок',q):
        return 'inventory',''
    if desk and re.search(r'первы\w* .*файл|последн\w* измен',q) and 'экран' not in q:
        return 'inventory',''
    if desk and re.search(r'(?:какие|покажи|перечисли|найди|что за) (?:у меня |там |на нем )?(?:файлы|папки|проекты)',q) and not re.search(r'открыт|программ|приложени|окна|целиком|что у меня (?:сейчас )?на рабочем',q):
        return 'inventory',''
    if (desk and re.match(r'^(?:посмотри|расскажи|опиши|покажи|что у меня|что сейчас|что на)',q)
            and not re.match(r'^(?:покажи (?:файлы|папки)|что за папки)',q)
            or re.search(r'^(?:посмотри,? )?что у меня (?:сейчас )?открыто на компьютере',q)):
        return 'overview',''
    if (desk and re.search(r'файл|папк|проект',q) or
            re.match(r'^(?:найди (?:все )?[a-z0-9]{1,10}[- ]файл|есть ли (?:у меня )?папка |найди проект |найди папку |найди файл (?:по названию |с именем )?|покажи папку |(?:перечисли|покажи) содержимое папки |(?:что|какие файлы|покажи файлы) в папке )',q)):
        return 'inventory',''
    if (re.search(r'^(?:какие|покажи|перечисли|список).*(?:окна|окон|приложени|программ)',q)
            and re.search(r'открыт|запущен|окна|окон|сейчас',q)
            or re.fullmatch(r'что у меня (?:сейчас )?открыто(?: кроме луны| кроме luna)?',q)):
        return 'windows',''
    look = re.fullmatch(r'(?:посмотри|опиши|проанализируй)(?:,? что (?:у меня )?(?:сейчас )?(?:происходит )?)?\s*(?:в |на )(?:окне |окно )?(.+)',text,re.I)
    if look and not re.search(r'экран|монитор|рабочий стол|это окно|этом окне|файл|папк',q):
        return 'inspect',look[1]
    return None


class DesktopAgent:
    def __init__(self, engine):
        self.engine = engine
        self.inventory = DesktopInventory(engine)
        self.windows = WindowManager()
        self.controller = DesktopController(engine,self.windows)
        self.vision = VisionEngine(engine)

    def monitor(self,cancelled,*,existing=False):
        manager = self.engine.screen
        if existing:
            # General overviews may reuse an active session, never open a picker.
            with manager.condition:
                if manager.source==2:
                    raise ValueError('Источник · Окно. Для обзора выбери монитор.')
                if manager.state!='Активно' or manager.source!=1:
                    raise ValueError('Захват монитора не активен.')
                session = manager.stop_event
            frame, = manager.collect(1,cancelled,expected_session=session)
        else:
            from .capture import ScreenCaptureManager
            options={'expected_session':manager.stop_event} if isinstance(manager,ScreenCaptureManager) else {}
            frame, = manager.collect(1,cancelled,**options)
        if cancelled() or getattr(frame,'session',None) is not manager.stop_event:
            raise InterruptedError
        if not frame.fresh:
            raise ValueError('Нет свежего кадра KDE.')
        if manager.source!=1 or frame.source!=1:
            raise ValueError('Источник · '+manager.source_name+'. Для обзора выбери «Экран → Монитор → Сменить источник».')
        return frame

    def ready_monitor(self,progress,cancelled):
        frame = self.monitor(cancelled)
        manager = self.engine.screen
        session = getattr(frame,'session',manager.stop_event)
        def stopped():
            return cancelled() or session.is_set() or session is not manager.stop_event
        progress('', 'Подготовка зрения до переключения окон')
        self.vision.warmup(stopped)
        if stopped():
            raise InterruptedError
        return session

    def desktop_view(self,progress,cancelled):
        manager = self.engine.screen
        session = self.ready_monitor(progress,cancelled)
        with self.controller.action('Показать рабочий стол для одного снимка и вернуть окна',cancelled) as check:
            restore = not self.windows.show_desktop()
            check()
            if session.is_set():
                raise InterruptedError
            try:
                if restore:
                    self.windows.show_desktop(True)
                    if session.wait(.5):
                        raise InterruptedError
                check()
                if not self.windows.show_desktop():
                    raise ValueError('Рабочий стол не показан.')
                deadline = monotonic()+4
                def stopped():
                    check()
                    if monotonic()>deadline:
                        raise ValueError('Не дождалась свежего кадра рабочего стола.')
                    return False
                frame, = manager.collect(1,stopped,expected_session=session)
                if not self.windows.show_desktop():
                    raise ValueError('Окна вернулись до завершения снимка.')
            finally:
                if restore:
                    self.windows.show_desktop(False)
        if cancelled() or session.is_set() or session is not manager.stop_event:
            raise InterruptedError
        return self.vision.analyze(frame,'Опиши видимые значки, подписи и фон рабочего стола на выбранном мониторе.',progress,cancelled)

    def firefox(self,kind,items,question,progress,cancelled):
        names = {'firefox','firefox-esr','org.mozilla.firefox'}
        matches = [w for w in items if any(w.get(k,'').casefold() in names for k in ('app','resource'))]
        if not matches:
            self.engine.outcome='not_found'
            return 'KWin не нашёл открытых окон Firefox.'
        titles = ['Firefox · '+(w['title'] or 'без заголовка')+(' (свёрнуто)' if w['minimized'] else '') for w in matches]
        if kind=='browser_tabs':
            self.engine.outcome='partial'
            titles.append('KWin показывает заголовок текущей вкладки каждого окна. Фоновые вкладки недоступны.')
        if kind=='browser_page':
            if len(matches)>1:
                self.engine.outcome='waiting'
                return 'Какое окно Firefox посмотреть? Скажи «Переключись на <ID> и опиши окно».\n'+self.windows.format(matches)
            try:
                return self.inspect(matches[0],progress,cancelled,question)
            except ValueError as exc:
                self.engine.outcome='partial'
                titles.append('Не удалось проверить страницу. '+str(exc))
        return '\n'.join(titles)

    def inspect(self,target,progress,cancelled,question=None):
        def identity(window):
            return tuple(window.get(k) for k in ('id','pid','app','title','output'))
        expected = identity(target)
        session = self.ready_monitor(progress,cancelled)
        self.controller.activate(target,cancelled)
        if session.wait(.45) or cancelled():
            raise InterruptedError
        frame, = self.engine.screen.collect(1,cancelled,expected_session=session)
        active = self.windows.active(self.windows.list())
        if not active or active['id']!=target['id']:
            raise ValueError('Окно потеряло фокус. Кадр не передан модели.')
        if identity(active)!=expected:
            raise ValueError('Окно или заголовок вкладки изменились до получения кадра.')
        bounds = self.engine.screen.geometry
        if bounds:
            x,y,width,height = bounds
            if not (x<=active['cx']<x+width and y<=active['cy']<y+height):
                raise ValueError('Окно находится на другом мониторе. Смени источник.')
        elif len({w['output'] for w in self.windows.list()})>1:
            raise ValueError('Не удалось сопоставить окно с выбранным монитором.')
        answer = self.vision.analyze(frame,question or 'Опиши содержимое активного окна и что в нём происходит. Если оно не видно, скажи об этом.',progress,cancelled,streaming=False)
        current = self.windows.active(self.windows.list())
        if cancelled() or session.is_set() or session is not self.engine.screen.stop_event:
            raise InterruptedError
        if not current or identity(current)!=expected:
            raise ValueError('Окно или заголовок вкладки изменились во время анализа. Повтори запрос.')
        return 'Активное окно · '+active['app']+'\n'+answer

    @timed('tools')
    def run(self,request,question,progress,cancelled,*,partial=None):
        kind, name = request
        progress('', 'Рабочий стол · '+{'overview':'обзор','inventory':'файлы','remote':'управление KDE',
                    'wallpaper':'обзор без окон',
                    'back':'возврат','revoke':'отзыв доступа','inspect':'осмотр'}.get(kind,'окна KWin'))
        if cancelled():
            raise InterruptedError
        if kind=='revoke':
            self.controller.revoke()
            return 'Управление остановлено. Сохранённое разрешение отозвано.'
        if kind=='clarify':
            return name
        if kind=='launch':
            return self.controller.launch(name,cancelled)
        if kind=='back':
            return self.controller.back(cancelled)
        if kind=='remote':
            return self.controller.remote(name,cancelled)
        if kind=='shortcut':
            return 'Ищешь файл ярлыка .desktop или открытое окно приложения?'
        if kind=='wallpaper':
            return self.desktop_view(progress,cancelled)
        if kind=='inventory':
            return self.inventory.list(question,cancelled)
        if kind in ('overview','screen_overview'):
            include_files = kind=='overview'
            sections = []
            from .metrics import current
            trace=current.get()
            def record(source):
                if trace:
                    trace.observations.append((source,monotonic()-trace.start))
            def files():
                if not trusted and not re.search(r'файл|папк|папок|проект',question,re.I):
                    return 'Нет разрешения на список файлов.'
                return self.inventory.list(question,cancelled,True)

            def windows():
                items = self.windows.list()
                if re.search(r'программ|приложени|окна|окон|подробн',question,re.I):
                    return self.window_list(items)
                active = self.windows.active(items)
                if not active:
                    return f'Открытых окон — {len(items)}.'
                return f"Сейчас активно {active['app']} · {active['title'][:88]}. Окон — {len(items)}."

            with ThreadPoolExecutor(max_workers=2,thread_name_prefix='desktop') as pool:
                window_task = pool.submit(windows)
                trusted = include_files and self.engine.access.allows(self.inventory.root,'list_directory')
                file_task = pool.submit(files) if trusted else None
                sources = [window_task.result]
                if include_files:
                    sources.append(file_task.result if file_task else files)
                for source,obtain in zip(('KWin','directory'),sources):
                    try:
                        sections.append(obtain())
                        if source=='KWin' or trusted:
                            record(source)
                    except InterruptedError:
                        raise
                    except (ValueError,OSError) as exc:
                        self.engine.outcome="partial"
                        sections.append(str(exc))
            if cancelled():
                raise InterruptedError
            if partial:
                partial('\n\n'.join(sections)+'\n\n')
                sections.clear()
            if self.engine.screen is None:
                self.engine.outcome='partial'
                return '\n\n'.join(sections+['Наблюдение за экраном выключено.'])
            try:
                from .vision import StaleFrame
                session=self.engine.screen.stop_event
                generation=self.engine.access.generation
                for attempt in range(2):
                    if (cancelled() or session.is_set() or session is not self.engine.screen.stop_event
                            or generation!=self.engine.access.generation):
                        raise InterruptedError
                    frame=self.monitor(cancelled,existing=True)
                    if frame.session is not session:
                        raise InterruptedError
                    record('PipeWire')
                    if trace:
                        trace.capture(frame)
                    try:
                        answer=self.vision.analyze(frame,'Кратко опиши только видимую часть монитора. Если рабочий стол перекрыт окном чата, скажи об этом. Не перечисляй скрытые файлы.',progress,cancelled,streaming=False)
                        break
                    except StaleFrame:
                        if attempt:
                            raise
                        progress('', 'Проверяю новый кадр после запуска модели')
                if cancelled() or frame.session.is_set() or frame.session is not self.engine.screen.stop_event:
                    raise InterruptedError
                record('Vision')
                sections.insert(0,'На мониторе · '+answer)
            except (ValueError,RuntimeError) as exc:
                self.engine.outcome='partial'
                sections.insert(0,str(exc))
            return '\n\n'.join(sections)
        if kind.startswith('browser_') or kind=='previous_tab':
            access=self.engine.access
            if access and access.decision('browser','firefox',task=getattr(self.engine,'request_id',''),
                                          consume=kind!='previous_tab') is False:
                self.engine.outcome='forbidden'
                return 'Чтение браузера запрещено в матрице прав.'
        items = self.windows.list()
        if kind.startswith('browser_'):
            return self.firefox(kind,items,question,progress,cancelled)
        if kind=='previous_tab':
            return self.controller.previous_tab(items,cancelled)
        if kind=='close':
            target = self.windows.match(items,name) if name else self.windows.active(items)
            return self.controller.close_window(target,cancelled)
        if kind=='windows':
            if 'кроме' in question.casefold():
                items = [w for w in items if w['app'].casefold()!='luna']
            return self.window_list(items)
        if kind=='title':
            active = self.windows.active(items)
            return (active and active['title']) or 'Не удалось определить заголовок активного окна.'
        if kind=='active':
            return self.windows.format([w for w in items if w['active']])
        target = self.windows.match(items,name,fragment=kind in ('switch','named'))
        if kind=='named':
            from .applications import window_browser
            key=window_browser(target)
            if key and self.engine.access.decision('browser',key,task=getattr(self.engine,'request_id',''),
                                                   consume=True) is False:
                self.engine.outcome='forbidden'
                return 'Чтение заголовка браузера запрещено.'
            return self.windows.format([target])
        if kind=='switch':
            self.controller.activate(target,cancelled)
            return 'Активно · '+target['app']
        if kind=='inspect':
            return self.inspect(target,progress,cancelled)
        raise ValueError('Неизвестное действие рабочего стола.')

    def window_list(self,items):
        from .applications import window_browser,window_app
        access=self.engine.access
        def permitted(w):
            if not access:
                return False
            task=getattr(self.engine,'request_id','')
            key=window_app(w)
            return (access.decision('screen',key,task=task) is not False and
                    (not window_browser(w) or access.decision('browser',key,task=task) is not False))
        visible=[w for w in items if permitted(w)]
        result=self.windows.format(visible,compact=True)
        if len(visible)!=len(items):
            self.engine.outcome='partial'
            return result+'\nЧасть окон скрыта правилами доступа.'
        return result
