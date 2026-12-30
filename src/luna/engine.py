import subprocess, tempfile, time, json, re
from pathlib import Path
from contextlib import contextmanager
import httpx
from .config import RUNTIME, MODEL, DEFAULT_CONTEXT, OUTPUT
from .config import LARGER_MODEL, LARGER_FILE, LARGER_SIZE, LARGER_SHA, ANSWER_LIMITS
from .documents import documents
from . import binding
from .core import analyze, route, context
from .provenance import revision
from .context import build
from .metrics import current as active_trace, timed, span

@contextmanager
def serving(engine,cancelled=lambda:False):
    from .local_stream import Request
    owner=Request(engine,cancelled)
    engine.stream_socket=None
    engine.active=owner
    engine.serving=True
    try:
        owner.check()
        with engine.client() as client:
            client.luna_engine=engine
            yield client
    except httpx.HTTPError:
        owner.check()
        raise
    finally:
        engine.stream_socket=None
        try:
            engine.active=None
            owner.settle()
        finally:
            engine.active=None
            engine.serving=False


class Engine:
    def __init__(self, folder=None, limit=DEFAULT_CONTEXT, model=MODEL, output=OUTPUT):
        self.model = model
        self.output = output if output in ANSWER_LIMITS else OUTPUT
        self.thinking = 'auto'
        self.tool_root = self.approve = None
        self.last_files = {}
        self.created_files = {}
        self.receipts = {}
        self.receipt = None
        self.pending_plan = self.completed_plan = None
        self.selections = {}
        self.groups = {}
        self.web_sources = {}
        self.order_prompts = {}
        self.topic_prompts = {}
        self.checkpoints = {}
        self.name_order = set()
        self.request_id = ''
        self.seen_requests = set()
        self.screen = self.vision = self.access = None
        self.preview = self.desktop = self.resources = None
        self.serving = False
        self.active = self.slots = None
        self.stream_socket = None
        self.running_threads = None
        self.threads = 4
        self.batch = None
        self.identity = None
        self.verified = self.proof = None
        self._verified_files = {}
        self.last_ids = ()
        self.folder = folder
        self.limit = self.requested = limit
        self.excerpts = ""
        self.temp = tempfile.TemporaryDirectory(prefix='luna-')
        self.sock = self.temp.name+'/luna.sock'
        self.process = None
        self.interrupted = None

    def forget_chat(self,chat):
        for mapping in (self.groups,self.web_sources,self.selections,self.receipts,self.last_files,self.order_prompts,self.topic_prompts,self.checkpoints):
            for key in tuple(mapping):
                if key[:2]==(self.folder,chat):
                    del mapping[key]
        self.name_order={k for k in self.name_order if k[:2]!=(self.folder,chat)}
        for attr in ('pending_plan','completed_plan'):
            task=getattr(self,attr)
            if task and task[0][:2]==(self.folder,chat):
                setattr(self,attr,None)

    def client(self):
        from .local_stream import Transport
        return httpx.Client(transport=Transport(self.active) if self.active else httpx.HTTPTransport(uds=self.sock),
                            base_url='http://localhost',timeout=httpx.Timeout(150,connect=3),trust_env=False)

    @timed('startup')
    def start(self,cancelled=lambda:False):
        if cancelled():
            raise InterruptedError
        # SIGKILL is asynchronous. A request immediately following an index
        # cancellation must not reuse the dying server or its Unix socket.
        if self.interrupted is not None:
            self.interrupted.wait(timeout=5)
            self.interrupted = None
        from .vision import NAME, WEIGHTS
        from . import qwen35 as q
        paths = {NAME:[w[0] for w in WEIGHTS],MODEL:[RUNTIME/'qwen.gguf'],
                 LARGER_MODEL:[LARGER_FILE],q.PROFILE:[q.MODEL.path],
                 q.VISION:[q.MODEL.path,q.PROJECTOR.path]}
        if self.model not in paths:
            raise ValueError('Неизвестная модель.')
        def identity():
            from .file_tools import stamp
            return (self.model,self.requested,self.threads,self.batch,
                    tuple(paths[self.model]),tuple(binding.expected(self.model)),
                    tuple(stamp(path.stat()) if path.is_file() else None for path in paths[self.model]))
        current = identity()
        if self.process and self.process.poll() is None:
            try:
                if self.identity==current:
                    with self.client() as client:
                        with span('health'):
                            healthy=client.get('/health',timeout=3).is_success
                        if healthy:
                            binding.check(self)
                            return
            except httpx.HTTPError:
                pass
            self.stop()
        self.identity = None
        Path(self.sock).unlink(missing_ok=True)
        model = paths[self.model][0]
        if self.model==NAME and any(item is None for item in current[-1]):
            raise ValueError('Нет весов для базового зрения.')
        from .resources import memory,GIB
        from .config import profiles
        minimum = 3 if self.model==NAME else profiles()[q.PROFILE if self.model==q.VISION else self.model].ram

        def check_memory():
            available = memory().get('MemAvailable')
            if available is not None and available<minimum*GIB:
                raise ValueError(f'Для загрузки модели освободи минимум {minimum} ГиБ RAM.')

        # Avoid reading gigabytes when loading is already impossible. Recheck
        # after a long verification, even if it succeeded.
        check_memory()
        # Remember only verified file metadata per profile for this Engine.
        # A restarted process still gets fresh fstat, props, peer and maps checks.
        files = current[-3:]
        verifying = self._verified_files.get(self.model)!=files
        extra = []
        if self.model in (q.PROFILE,q.VISION):
            if verifying:
                with span('verify_model'):q.MODEL.verify(cancelled,expected=current[-1][0])
                if self.model==q.VISION:
                    with span('verify_projector'):q.PROJECTOR.verify(cancelled,expected=current[-1][1])
            from .thinking import server_args
            extra = server_args(vision=self.model==q.VISION)
            if self.model==q.VISION:
                extra += ['--mmproj',str(q.PROJECTOR.path),'--image-max-tokens','768']
        elif self.model==NAME:
            from .vision import verify
            verify(cancelled,expected=current[-1])
            model = WEIGHTS[0][0]
            extra = ['--mmproj',str(WEIGHTS[1][0]),'--image-max-tokens','768']
        else:
            size = LARGER_SIZE if self.model==LARGER_MODEL else 1117320736
            if not model.is_file() or model.stat().st_size!=size:
                raise ValueError('Файл модели отсутствует или повреждён.')
            if verifying:
                from .config import public_name
                try:
                    with span('verify_model'):
                        q.Component(model.name,model.resolve(),size,binding.expected(self.model)[0]).verify(cancelled,expected=current[-1][0])
                except ValueError as exc:
                    raise ValueError('Не прошла проверка весов '+public_name(self.model)+'.') from exc
        if verifying:
            check_memory()
        if current!=identity():
            raise ValueError('Веса изменились при проверке.')
        self.verified = current
        if cancelled():
            raise InterruptedError
        self.running_threads = self.threads
        if self.resources and self.resources.load.pressure:
            self.running_threads = min(3,self.threads)
        if self.model==q.PROFILE:
            extra.extend(q.text_cpu_args(self.requested,self.running_threads))
        if self.batch in (4,6,8):
            batch=min(self.batch,3) if self.resources and self.resources.load.pressure else self.batch
            extra.extend(['--threads-batch',str(batch)])
        self.weight_paths = paths[self.model]
        self.last_ids = ()
        self.proof = None
        with binding.pinned(self.weight_paths,current[-1]) as fds:
            if len(fds)>1:
                extra[extra.index('--mmproj')+1]=f'/proc/self/fd/{fds[1]}'
            self.process = subprocess.Popen([str(RUNTIME/'llama-server'), '-m', f'/proc/self/fd/{fds[0]}',
                '--offline','-lv','4','--cache-ram','256', *extra, '--host', self.sock, '--no-webui', '-t',str(self.running_threads),'-c',str(self.requested),'-np','1','-a',self.model],
                pass_fds=fds,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,start_new_session=True)
        from .local_stream import Slots
        self.slots=Slots(self.process.stderr)
        try:
            with binding.observe_projector(self,fds,current[-1]),span('server_load'):
                limit = self._wait_ready(cancelled)
            if cancelled():
                raise InterruptedError
            if current!=identity():
                raise ValueError('Модель изменилась во время запуска.')
            if limit != self.requested:
                raise RuntimeError(f'Запрошено {self.requested} токенов, сервер выделил {limit}.')
            self.proof = binding.attest(self,current[-1],fds,self.props)
            self.limit = limit
            if self.proof and self.proof.get('confirmed') and None not in current[-1]:
                self._verified_files[self.model] = files
            self.identity = current
        finally:
            if self.identity is None:
                self.stop()

    def _wait_ready(self,cancelled):
        with self.client() as c:
            deadline = time.monotonic()+60
            while time.monotonic()<deadline:
                if cancelled():
                    raise InterruptedError
                if self.process.poll() is not None:
                    raise RuntimeError('Не удалось запустить llama-server.')
                try:
                    with span('health'):
                        healthy=c.get('/health',timeout=1).is_success
                    if healthy:
                        aliases = c.get('/v1/models',timeout=3).raise_for_status().json()['data']
                        if not any(row['id']==self.model for row in aliases):
                            raise ValueError('Сервер сообщил другое имя модели.')
                        props = c.get('/props',timeout=3).raise_for_status().json()
                        self.props=props
                        return props['default_generation_settings']['n_ctx']
                except httpx.HTTPError:
                    pass
                except (KeyError,TypeError,json.JSONDecodeError) as exc:
                    raise RuntimeError('Некорректные параметры llama-server.') from exc
                time.sleep(.15)
        raise RuntimeError('Истекло время загрузки модели.')

    def stop(self):
        self.proof = self.identity = None
        self.last_ids = ()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def close(self):
        if self.resources and self.resources.engine is self:
            self.resources.close()
        if self.desktop:
            self.desktop.controller.stop.set()
            self.desktop.windows.close()
        if self.screen:
            self.screen.stop(shutdown=True)
        if self.vision:
            self.vision.close()
            self.vision = None
        self.stop()
        self.temp.cleanup()

    def cancel_request(self):
        for engine in (self,self.vision):
            if engine and (request:=engine.active):
                request.stop()

    def interrupt(self):
        if vision := self.vision:
            vision.interrupt()
        self._kill()

    def _kill(self):
        process = self.process
        if process and process.poll() is None:
            self.interrupted = process
            process.kill()

    def answer(self, history, question, paths, scope, emit, status, cancelled, progress=lambda *_:None, *, request_id=None):
        self.outcome = "ok"
        self.effect_requested = False
        self.tasks=None
        self.excerpts = ""
        self.evidence = None
        self.receipt = None
        self.recent = ()
        import uuid
        self.request_id = request_id or uuid.uuid4().hex
        if request_id is not None and self.folder is not None:
            from .storage import claim_request
            claim_request(self.folder,request_id)
        elif request_id:
            if request_id in self.seen_requests:
                raise ValueError('Этот запрос уже был принят. Проверь результат перед повтором.')
            self.seen_requests.add(request_id)
        if cancelled():
            raise InterruptedError
        turn_key=(self.folder,scope[0],self.tool_root)
        previous_web=self.web_sources.get(turn_key)
        if previous_web and paths:
            previous_web[4].active=False
        self.pending_order=self.order_prompts.pop(turn_key,None)
        self.pending_topic=self.topic_prompts.pop(turn_key,None)
        if not paths:
            from .capabilities import preference
            reply=preference(self,question)
            if reply:
                emit(reply)
                return 'Настройки Luna'
        from .preflight import command
        previous=self.pending_order or {}
        if not paths and (len(scope)==2 or scope[2]=='Авто'):
            short=question.casefold().strip(' !?.')
            if previous.get('order')=='condition' and short in ('только если есть обе','если есть обе','если есть оба'):
                original=previous['command']
                if previous['generation']!=getattr(self.access,'generation',None):
                    self.outcome='waiting'
                    emit('Доступ изменился. Укажи приложения заново.')
                    return 'Уточнение'
                question=re.split(r',? (?:только )?если ',original.original,flags=re.I)[0]+', только если есть обе'
            if previous.get('order')=='application' and previous['generation']==getattr(self.access,'generation',None):
                from .executive import resolve
                if re.fullmatch(r'[\w +#()-]{2,64}',question) and resolve(question) not in (None,'?'):
                    question='Открой '+question
            if previous.get('order')=='rank':
                from .selection import position
                from .task_state import directory_revision
                self.pending_order=None
                if re.fullmatch(r'(?:первый|второй|третий|четв[её]ртый|пятый|шестой|седьмой|восьмой|девятый|десятый|\d+(?:-й)?)(?: по имени)?',short):
                    if previous['generation']!=getattr(self.access,'generation',None) or previous['source_revision']!=directory_revision(self):
                        self.outcome='waiting'
                        emit('Каталог или доступ изменился. Повтори команду.')
                        return 'Уточнение'
                    number=position(short.split(' по ')[0]).stop
                    question=f"Открой {number}-й файл на рабочем столе"+(' по имени' if previous.get('named') or 'по имени' in short else '')
        with span('preflight'):
            self.command = cmd = command(question,self.request_id)
        prepared = cmd.text
        if previous_web and prepared and re.match(
                r'^(?:(?:а )?теперь про |новая тема|сменим тему|'
                r'(?:расскажи|объясни|поговорим|давай) (?:мне )?(?:о|об|про) |'
                r'что такое |кто такой |какая у |(?:узнай|проверь|найди|поищи|загугли)\b)',
                prepared.strip(), re.I):
            previous_web[4].active=False
        if cmd.kind=='instruction':
            emit('Для приложения нажми Meta, введи его название и нажми Enter. Для файла открой Dolphin и дважды нажми на документ.')
            return 'Справка'
        if cmd.missing=='condition':
            self.order_prompts[turn_key]=dict(order='condition',command=cmd,generation=getattr(self.access,'generation',None))
            self.outcome='waiting'
            emit('Какое условие проверить? Повтори команду с условием, например «только если есть обе».')
            return 'Уточнение'
        if self.pending_order and self.pending_order.get('order')=='condition':
            self.pending_order=None
        if cmd.missing=='application':
            self.order_prompts[turn_key]=dict(order='application',command=cmd,generation=getattr(self.access,'generation',None))
            self.outcome='waiting'
            emit('Как точно называется приложение в меню KDE?')
            return 'Уточнение'
        if prepared is None:
            self.outcome='waiting'
            emit('Ничего не запускаю. Нужна инструкция или запуск конкретного приложения?')
            return 'Уточнение'
        question=prepared
        from .applications import browser_key
        if not paths and (len(scope)==2 or scope[2]=='Авто'):
            if self.access and re.fullmatch(r'(?:луна,? )?(?:открой|запусти) браузер[.!?]*',question,re.I):
                pref=self.access.settings().value('prefs/browser','')
                if pref and browser_key(pref):
                    question='Открой '+pref
            site=re.fullmatch(r'(?:луна,? )?(?:открой|запусти) (.+?) и (?:там )?открой сайт[.!?]*',question,re.I)
            if site and (browser_key(site[1]) or site[1].casefold()=='браузер'):
                self.order_prompts[turn_key]=dict(order='url',browser=browser_key(site[1]) or 'браузер',generation=getattr(self.access,'generation',None))
                self.outcome='waiting'
                emit('Какой сайт открыть? Укажи название или публичный HTTPS-адрес.')
                return 'Уточнение'
            if self.pending_order and self.pending_order['order']=='url':
                if question.casefold().strip(' !?.') in ('отмена','стоп','отмени','не надо','передумал','передумала','cancel','stop','no','never mind'):
                    self.pending_order=None
                    self.outcome='cancelled'
                    emit('Отменила открытие сайта.')
                    return 'Интернет'
                from .web import navigation
                url_request='Открой '+self.pending_order['browser']+' и открой '+question
                from .releases import intent
                if (navigation(url_request) or intent(url_request)) and self.pending_order['generation']==getattr(self.access,'generation',None):
                    question=url_request
                self.pending_order=None
        if not paths and (len(scope)==2 or scope[2]=='Авто'):
            from .inventory import grouped
            with span('directory'):
                result=grouped(self,turn_key,question,cancelled)
            if result is not None:
                emit(result)
                return 'Рабочий стол'
            from .example import handle
            result=handle(self,turn_key,question,cancelled,progress)
            if result is not None:
                emit(result)
                return 'Локальные файлы'
        from .executive import dispatch
        source = dispatch(self,history,question,paths,scope,emit,cancelled,progress)
        if source is not None:
            return source
        # A second step can consume only the receipt issued during this turn.
        last_step = re.search(r'(?:,? (?:а затем|затем|потом|и) |[.] )открой (?:его|этот файл|документ)[.!]?$',question,re.I)
        if (last_step and not paths and (len(scope)==2 or scope[2]=='Авто')
                and re.search(r'\b(?:создай|замени|исправь|добавь|запиши|сохрани)\b',question,re.I)
                and not re.search(r'\b(?:не открывай|дословно)\b',question,re.I)):
            first = question[:last_step.start()]
            if first.count('«')==first.count('»') and first.count('"')%2==0:
                source = self._answer(history,first,paths,scope,emit,status,cancelled,progress)
                if self.receipt and self.receipt.request_id==self.request_id:
                    from .cards import open_document
                    try:
                        self.outcome='cancelled' if cancelled() else 'sent'
                        outcome = ('Открытие отменено.' if cancelled()
                                   else open_document(self,self.receipt))
                    except (ValueError,OSError):
                        self.outcome='partial'
                        outcome = 'Сохранено и проверено. Открытие не подтверждено. Проверь доступ и приложение.'
                    emit('\n'+outcome)
                else:
                    self.outcome='unavailable'
                    emit('\nНет подтверждённой записи для открытия.')
                return source
        return self._answer(history,question,paths,scope,emit,status,cancelled,progress)

    def _answer(self,history,question,paths,scope,emit,status,cancelled,progress):
        chat,previous,*settings = scope
        if not paths:
            from .arithmetic import answer as arithmetic
            value = arithmetic(question)
            if value is not None:
                emit(value)
                return 'Точная математика'
            if self.thinking!='deep' and 'python' in question.casefold():
                from .expressions import answer as expression
                value=expression(question)
                if value is not None:
                    emit(value)
                    return 'Вычисление выражения Python'
        self.screen_scope = (self.folder,chat,self.tool_root)
        mode,policy,default,memory,notes = settings or ('Авто','',self.model,True,True)
        from .vision import screen_intent, screen_answer
        if not paths and (lookup:=re.fullmatch(
                r'(?:луна,? )?(?:вспомни,? что я спрашивал[аи]?|найди) в (?:прошлых|старых) (?:чатах|диалогах) (?:про |о )?(.+)',
                question.strip(' ?!.'),re.I)):
            if not (previous and memory):
                raise ValueError('Включи память и разреши поиск по явной просьбе в настройках.')
            from .memory import search_chats
            emit(search_chats(self.folder,chat,lookup[1],cancelled))
            return 'Прошлые диалоги'
        if not paths and (lookup:=re.fullmatch(r'найди в памяти[ :]+(.+)',question.strip(),re.I)):
            if not memory:
                raise ValueError('Память отключена.')
            from .memory import related
            emit(related(self.folder,lookup[1],cancelled))
            return 'Память'
        if not paths and mode=='Авто':
            from .web import answer as public_answer
            with span('web'):
                result = public_answer(self,(self.folder,chat,self.tool_root),question,progress,cancelled)
            if result is not None:
                emit(result)
                return 'Интернет'
        if not paths and re.fullmatch(r'(?:какая у тебя модель|какая модель (?:активна|загружена)|назови свою модель)[?.!]*',
                                      question.strip(),re.I):
            from .config import model_label
            running = self.process and self.process.poll() is None
            emit(model_label(self.model) if running else 'Сейчас модель не загружена.')
            return ''
        from .review import REQUEST
        review = REQUEST.fullmatch(question.strip(' .!?')) if not paths and mode=='Авто' else None
        intent = screen_intent(question) if not review else ''
        if intent == 'stop':
            if self.screen:
                self.screen.stop()
                if self.access:
                    self.access.settings().setValue('observeOnStart',False)
            self.intent = 'Экран'
            emit('Наблюдение остановлено.')
            return 'Экран'
        key = (self.folder,chat,self.tool_root)
        from .scaffold import target, build as build_project
        manifest = target(question) if mode=='Авто' and not paths else None
        resume = not paths and mode=='Авто' and re.fullmatch(
            r'продолж(?:ай|и)(?: предыдущую задачу| задачу| план)?[.!]?',question.strip(),re.I)
        if resume and self.pending_plan and self.pending_plan[0]==key:
            manifest = self.pending_plan[1]
        elif resume and 'задач' in question.lower():
            raise ValueError('В этом диалоге нет прерванного плана. Уточни задачу.')
        if not paths and re.fullmatch(r'отмени последнее действие[.!]?',question.strip(),re.I):
            emit('Автоматический откат недоступен. Файлы и окна оставлены без изменений.')
            return 'Проверка действий'
        if not paths and re.fullmatch(r'ты точно это сделал[а]?[?!.]*',question.strip(),re.I):
            if not self.completed_plan or self.completed_plan[0]!=key:
                emit('Нет подтверждённого плана для повторной проверки. Уточни действие.')
            else:
                from .scaffold import recheck
                emit(recheck(self,self.completed_plan[1],cancelled))
            return 'Проверка действий'
        self.completed_plan = None
        from .desktop import route as desktop_route
        from .screen_detail import follow_region,visual_request
        from .desk_query import parse
        if mode=='Авто' and not paths and self.desktop and key in self.selections and not self.pending_order:
            from .selection import category_request
            query,total=category_request(self,key,question,cancelled)
            if total is not None:
                emit(total)
                return 'Локальные файлы'
            if query:
                question=query
        spec = parse(question)
        from .task_state import file_choice,directory_revision
        pending = self.pending_order
        q = question.casefold().replace('ё','е').strip(' .!?')
        if (mode=='Авто' and not paths and re.search(r'\b(?:значок|значка|иконку)\b',q)
                and re.search(r'рабочем столе|по расположению',q)):
            self.outcome='no_coordinates'
            emit('Нет точных координат значков. Укажи имя документа или выбери его из списка файлов.')
            return 'Уточнение'
        q=re.sub(r' файл (по имени|по расположению(?: значков)?) (на (?:моем )?рабочем столе)$',r' файл \2 \1',q)
        opening_rank = self.command.verb=='открой' and bool(re.fullmatch(
            r'(?:луна,? )?открой (?:первый|второй|третий|четвертый|пятый|шестой|седьмой|восьмой|девятый|десятый|\d+(?:-й)?) файл на (?:моем )?рабочем столе(?: по имени| по расположению(?: значков)?)?',q))
        if (mode=='Авто' and not paths and self.command.verb=='открой' and 'рабочем столе' in q
                and 'файл' in q and not opening_rank and not re.search(r'\.\w+',q)):
            self.outcome='waiting'
            if re.fullmatch(r'(?:луна,? )?открой файл(?: номер)? на (?:моем )?рабочем столе(?: по имени)?',q):
                self.order_prompts[key]=dict(file_choice(self,None),order='rank',named='по имени' in q,task=self.command.task)
            emit('Уточни номер файла и порядок, например «Открой седьмой файл на рабочем столе по имени».')
            return 'Уточнение'
        if pending and pending['order']=='full':
            if (not paths and mode=='Авто' and q in ('да','давай','из полного','из полного списка')
                    and self.selections.get(key) is pending['listing']):
                from .selection import fresh
                if not self.access or self.access.generation!=pending['generation']:
                    raise ValueError('Доступ изменился. Запроси список заново.')
                listing=fresh(self,pending['listing'],cancelled)
                item=listing[pending['rank']-1]
                self.receipts[key]=item
                self.last_files[key]=item.path
                emit(item.path)
                return 'Локальные файлы'
            pending=None
        by_name=q in ('по имени','по названию','да, по имени') or (
            q in ('да','давай','покажи') and pending)
        if not paths and mode=='Авто' and pending and (by_name or q in ('по расположению','по расположению значков','на экране')):
            if (pending['generation']!=getattr(self.access,'generation',None) or
                    pending['source_revision'] is not None and pending['source_revision']!=directory_revision(self)):
                self.outcome='waiting'
                emit('Состав каталога или доступ изменился. Укажи номер заново.')
                return 'Уточнение'
            opening_rank = pending.get('verb')=='открой'
            verb = 'Открой' if opening_rank else 'Назови'
            from dataclasses import replace
            self.command=replace(self.command,task=pending.get('task',self.command.task),verb=verb.casefold(),
                                 rank=pending['rank'],order='name' if by_name else 'grid')
            question = f"{verb} {pending['rank']}-й файл на рабочем столе" + (' по имени' if by_name else ' по расположению значков')
            spec = parse(question)
            q = question.casefold()
            intent = screen_intent(question)
        action = desktop_route(question)
        follow_screen = not paths and mode=='Авто' and not (spec.blocked or spec.metadata or action==('inventory','')) and follow_region(question,history)
        if self.access and self.access.preset=='deny':
            self.selections.pop(key,None)
            self.receipts.pop(key,None)
            self.last_files.pop(key,None)
            if action and action[0]=='revoke':
                self.desktop.controller.revoke()
                emit('Управление остановлено.')
                return 'Рабочий стол'
            if paths or action or intent or review or follow_screen or manifest or mode=='Экран' or re.search(
                    r'^(?:луна,? )?(?:открой|удали|прочитай|запиши|сохрани|замени|переименуй|перемести|создай файл|добавь в файл)\b',
                    question.strip(),re.I):
                raise ValueError('Инструменты запрещены в настройках доступа.')
            mode = 'Без файлов'
        if paths and mode not in ('Без файлов','Экран'):
            from .study import solve
            result = solve(self,paths,question,cancelled,progress)
            if result is not None:
                emit(result)
                if (trace:=active_trace.get()) and trace.route=='attachment_ocr_vlm_arithmetic':
                    return 'Фото · OCR и зрение · локальное вычисление'
                return 'Фото · локальная проверка'
        if review:
            if not self.tool_root or not self.access:
                raise ValueError('Выбери папку проектов и разреши чтение.')
            from .review import prepare
            path,code,task,review_stamp = prepare(self,review,progress,cancelled)
            paths = [str(path)]
            question = 'Проанализируй исходник. Отдели наблюдаемые факты от гипотез. Не выполняй код. '+task
            mode = 'Все файлы'
        if mode=='Авто' and not paths:
            from .pdf_search import search as search_pages
            result = search_pages(self,key,question,progress,cancelled)
            if result is not None:
                emit(result)
                return 'Локальные файлы'
            if self.access and q in ('проверь действие','заверши проверку действия'):
                from .pilot import Run,observe,Checkpoint
                cp=Checkpoint(self,chat,'effect')
                if not cp.data.get('steps'):
                    raise ValueError('Нет действия для сверки.')
                result=observe(Run(self,progress,cancelled),cp)
                if q.startswith('заверши'):
                    cp.save('acknowledged')
                emit(result)
                return 'Проверка действий'
            if spec.conflict:
                emit('Нужно только число или список имён?')
                self.outcome = 'waiting'
                return 'Уточнение'
            if opening_rank and spec.visual and 'по расположению' not in q:
                self.outcome='no_coordinates'
                emit('Расположение значков недоступно. Укажи имя файла.')
                return 'Уточнение'
            if spec.blocked and (action and action[0] in ('overview','screen_overview','inspect','wallpaper','browser_page') or spec.visual):
                emit('Без экрана могу проверить список по имени. Подойдёт?')
                self.outcome = 'waiting'
                return 'Уточнение'
            if spec.visual and re.search(r'по расположению|по рядам|значок.*(?:слева|справа)',q):
                from .selection import position
                rank=position(q)
                if (rank and rank.start is not None and rank.start>=0 and rank.stop==rank.start+1
                        and 'файл' in q and not spec.extension):
                    self.order_prompts[key]=dict(file_choice(self,rank.stop,True),verb='открой' if opening_rank else 'назови',task=self.command.task)
                    offer = 'Открыть' if opening_rank else 'Назвать'
                    emit(f'Не могу подтвердить расположение значков. {offer} {rank.stop}-й файл по имени?')
                else:
                    emit('Не могу подтвердить расположение значков. Могу перечислить файлы по имени.')
                self.outcome = 'no_coordinates'
                return 'Уточнение'
            if action==('inventory','') and self.desktop:
                from .selection import position
                rank = position(q)
                if rank is None and re.search(r'файл (?:номер|№)\s*$',q):
                    emit('Какой номер файла нужен?')
                    self.outcome = 'waiting'
                    return 'Уточнение'
                ambiguous = (rank and rank.start is not None and rank.start>=0 and
                             rank.stop==rank.start+1 and 'файл' in q and
                             (opening_rank or 'по счету' in q or rank.start>0 and spec.desktop
                              and not re.search(r'\d|номер|№',q)) and
                             not re.search(r'с конца|измен|из них|по дате|по имени|первых',q))
                order=self.access.settings().value('prefs/order','') if self.access else ''
                if ambiguous and not spec.extension and order!='по имени' and (key not in self.name_order or order or opening_rank):
                    self.desktop.inventory.trace = dict(route='clarify',reason='order',seen=0)
                    self.order_prompts[key] = dict(file_choice(self,rank.stop),task=self.command.task,verb='открой' if opening_rank else 'назови')
                    self.selections.pop(key,None)
                    self.receipts.pop(key,None)
                    self.last_files.pop(key,None)
                    emit('Считать по имени? По расположению значков пока определить не могу.')
                    self.outcome = 'waiting'
                    return 'Уточнение'
            if not action and not re.search(r'из них|из этих|по имени|по расположению',q):
                self.name_order.discard(key)
            if self.access and not manifest:
                from .project_task import dispatch as review_task
                answer=review_task(self,chat,question,progress,cancelled)
                if answer is not None:
                    if cancelled():
                        raise InterruptedError
                    emit(answer)
                    return 'Обзор проекта'
                from .skills import dispatch
                result = dispatch(self,question,progress,cancelled,chat=chat)
                if result is not None:
                    emit(result)
                    return 'Локальные навыки'
            if manifest:
                if not self.tool_root:
                    raise ValueError('Выбери папку проекта в настройках доступа.')
                self.intent = 'Проект'
                self.pending_plan = (key,manifest)
                try:
                    result = build_project(self,chat,manifest,progress,cancelled)
                except (InterruptedError,ValueError):
                    if self.access:
                        self.access.record('План',manifest[0],'Прерван')
                    raise
                self.pending_plan = None
                self.completed_plan = (key,manifest)
                emit(result)
                return 'Локальные файлы'
            explicit_desktop = self.desktop and action and action[0] in ('screen_overview','inventory','browser_title','browser_tabs','browser_page','wallpaper','remote')
            if not explicit_desktop and ((intent and visual_request(question)) or follow_screen):
                return screen_answer(self,question,emit,progress,cancelled)
            if re.match(r'^(?:луна,? )?(?:пожалуйста,? )?скопируй\b',question.strip(),re.I):
                copy = re.fullmatch(r'(?:луна,? )?(?:пожалуйста,? )?скопируй (?:файл |документ )?'
                                    r'(?:«([^«»]+)»|([\w./-]+)) (?:в|как) (?:файл )?(?:«([^«»]+)»|([\w./-]+))',
                                    question.strip(' !.'),re.I)
                if not self.tool_root or not self.access or not copy:
                    raise ValueError('Укажи папку доступа и два пути, например «Скопируй a.txt в b.txt».')
                from .pilot import Run,effect
                source,dest = copy[1] or copy[2],copy[3] or copy[4]
                result = effect(Run(self,progress,cancelled),chat,'copy',source,dest)
                self.receipts[key] = self.receipt
                self.last_files[key] = dest
                self.selections.pop(key,None)
                emit(result)
                return 'Локальные файлы'
            from .cards import opening
            opened = opening(self,key,question,cancelled)
            if opened:
                self.outcome='sent'
                emit(opened)
                return 'Локальные файлы'
            if self.tool_root and self.approve and len(question)<=1200:
                from .writing import explicit,creative
                operation = explicit(question,self.last_files.get(key,''))
                from .tools import direct_read
                if direct_read(question) or operation and not creative(operation[2]):
                    from .tools import perform
                    self.intent = 'Локальные файлы'
                    return perform(self,None,question,chat,emit,progress,cancelled)
            from .selection import follow
            answer = None if spec.metadata and 'из этих' not in q else follow(self,key,question,cancelled,progress,policy,default,history)
            if answer is not None:
                emit(answer)
                return 'Локальные файлы'
        if self.desktop:
            if action and (action[0]=='revoke' or mode=='Авто' or mode=='Экран' and action[0] in ('overview','screen_overview','inspect','wallpaper','browser_page')):
                self.intent = 'Рабочий стол'
                try:
                    if action[0]=='inventory':
                        self.selections.pop(key,None)
                        self.last_files.pop(key,None)
                        self.receipts.pop(key,None)
                    if action==('launch','code'):
                        from .pilot import Run,effect
                        result = effect(Run(self,progress,cancelled),chat,'launch')
                    elif action[0]=='remote' and action[1].startswith('alt'):
                        from .pilot import Run,effect
                        result = effect(Run(self,progress,cancelled),chat,'switch',action[1])
                    elif action[0] in ('overview','screen_overview'):
                        result = self.desktop.run(action,question,progress,cancelled,partial=emit)
                    else:
                        if action[0] in ('clarify','shortcut'):
                            self.outcome='waiting'
                        if action[0] in ('launch','remote','revoke','wallpaper','back','switch','close','previous_tab'):
                            self.effect_requested=True
                        result = self.desktop.run(action,question,progress,cancelled)
                except InterruptedError:
                    raise
                except OSError as exc:
                    raise ValueError('Нет доступа к папке или службе рабочего стола.') from exc
                if cancelled():
                    raise InterruptedError
                if action[0]=='inventory':
                    from .selection import snapshot
                    inventory = self.desktop.inventory
                    if inventory.trace.get('complete') and ('по имени' in q or spec.numbered or inventory.trace.get('preview')):
                        self.name_order.add(key)
                    if not inventory.trace.get('complete'):
                        self.name_order.discard(key)
                    self.selections[key] = snapshot(inventory)
                    if inventory.selection and (pick:=inventory.pick):
                        selected_items = inventory.selection[pick]
                        from .inventory import recent_request
                        if recent_request(question) and len(selected_items)<=5:
                            self.recent = selected_items
                        if len(selected_items)==1:
                            self.receipts[key] = selected_items[0]
                            self.last_files[key] = selected_items[0].path
                    if opening_rank:
                        from .cards import open_document
                        item = self.receipts.get(key)
                        if cancelled():
                            raise InterruptedError
                        if not item or not inventory.trace.get('complete'):
                            self.outcome='unavailable'
                        elif self.access.preset in ('deny','read'):
                            self.outcome='forbidden'
                            result='Открытие запрещено настройками доступа.'
                        else:
                            self.effect_requested=True
                            result=open_document(self,item)
                            self.outcome='sent'
                emit(result)
                from .vision import selected
                from .config import model_label
                if action[0].startswith('browser_') and not result.startswith('Активное окно ·'):
                    return 'Окна KWin'
                return 'Рабочий стол' + (' · '+model_label(selected(self)) if action[0] in ('inspect','browser_page','wallpaper') or result.startswith('На мониторе ·') else '')
        if not spec.blocked and (mode=='Экран' or mode=='Авто' and intent):
            return screen_answer(self,question,emit,progress,cancelled)
        request = analyze(question,paths,history,mode)
        if request.reset:
            self.pending_plan = None
            self.last_files.pop(key,None)
            self.selections.pop(key,None)
            self.receipts.pop(key,None)
        paths = request.paths
        self.intent = request.intent
        try:
            files = revision(paths)
        except OSError:
            files = None
        if paths:
            progress('', 'Чтение документов')
        if review:
            if files!={str(path):list(review_stamp)}:
                raise ValueError('Файл изменился до анализа.')
            with tempfile.TemporaryDirectory(prefix='luna-review-') as tmp:
                safe = Path(tmp)/path.name
                safe.write_text(code.replace('<|','< |').replace('|>','| >'))
                groups = documents([safe],question,None,cancelled,progress)
        else:
            groups = documents(paths,question,self.folder/'documents.sqlite3',cancelled,progress)
        if files is None or files!=revision(paths):
            raise ValueError('Вложения изменились при чтении. Повтори запрос.')
        from .core import missing_ids
        missing = missing_ids(question,groups)
        if missing:
            emit("В выбранных фрагментах не нашла "+", ".join(missing)+". Уточни код или выбери другой файл.")
            return ""
        warm = self.model if self.process and self.process.poll() is None else None
        model = route(request,policy,default,warm)
        if trace:=active_trace.get():
            from .config import public_name
            trace.selected='Авто' if policy=='Авто' else public_name(policy or default)
        if self.model!=model:
            self.stop()
            self.model = model
        extracts = []
        if cancelled():
            raise InterruptedError()
        progress('', 'Подготовка модели')
        self.start(cancelled)
        progress('', 'Подбор контекста')
        with serving(self,cancelled) as c:
            from .structure import shape,generate,format_options
            spec = shape(question) if not paths and not any(ext in question.lower() for ext in ('.txt','.md','файл','экран')) else None
            if not spec and self.tool_root and self.approve and not paths and mode=='Авто' and len(question)<=1200:
                from .tools import perform, needs_planner
                if needs_planner(question) and (source := perform(self,c,question,chat,emit,progress,cancelled)):
                    return source
            from .qwen35 import PROFILE
            from .thinking import decide,DEEP,Plan
            plan=decide(self.thinking,self.model,question,documents=bool(groups),review=bool(review),
                        constrained=bool(spec),load=self.resources.load if self.resources else None)
            if self.model==PROFILE and plan.mode!=DEEP and not (spec or groups or paths or review):
                from .quantitative import solve as solve_quantity
                number=solve_quantity(c,self,question,cancelled,status,progress)
                if number is not None:
                    emit(number)
                    return 'Max · Расчёт по выражению'
            history,memories = context(self.folder,request,history,files,question,chat,previous,memory,notes)
            suffix,options = ('',{}) if groups or spec else format_options(question,compact=self.model==PROFILE)
            from .context import ContextOverflow
            while True:
                control=plan.controls(self.model) if not spec else {}
                try:
                    messages,used,source = build(c,self.limit,history,question,memories,groups,cancelled,
                                                 1800 if spec else self.output+plan.extra,extracts,
                                                 suffix=suffix,template_options=control,guide=plan.guide)
                    break
                except ContextOverflow:
                    # Keep every required source and the user's reply allowance.
                    if not (plan.budget or plan.guide):
                        raise
                    extracts.clear()
                    plan=Plan(plan.mode,plan.task,64 if plan.budget>64 else 0,limited=True)
            if spec:
                status(used)
                progress('', 'Проверка структуры')
                emit(generate(c,self.model,messages,spec))
                return ''
            if groups:
                self.evidence = dict(files=files,paths=list(map(str,paths)),extracts=extracts)
                self.excerpts = messages[-1]['content'].removesuffix('Вопрос: '+question).strip()
            status(used)
            # llama.cpp applies GBNF to the hidden channel too. Forcing a word
            # or number there can terminate a turn before any visible content.
            if plan.budget:
                options.pop('grammar',None)
                options.pop('temperature',None)
            payload = dict(model=self.model,messages=messages,stream=True,seed=42,
                           max_tokens=self.output+plan.extra,temperature=.15 if groups else .25,**control)
            payload.update(options)
            from .output_filter import VisibleText
            visible = VisibleText()
            complete = False
            trace = active_trace.get()
            usage_packet = {}
            payload['stream_options'] = {'include_usage':True}
            if trace:
                trace.begin_call(self.model,'answer',used,c,payload['messages'],template_options=control)
                plan.annotate(trace.inference[-1])
            progress('', 'Обдумываю ответ' if plan.budget else 'Генерация ответа')
            started=False
            with c.stream('POST','/v1/chat/completions',json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if cancelled():
                        break
                    if line.strip()=='data: [DONE]':
                        break
                    if not line.startswith('data:'):
                        continue
                    if trace:
                        trace.event('first_sse')
                    if trace and trace.first_http is None:
                        trace.first_http=time.perf_counter()-trace.start
                    packet = json.loads(line[5:])
                    if packet.get('timings'):
                        usage_packet = packet
                    if not packet.get('choices') and packet.get('usage'):
                        continue
                    if not packet.get('choices'):
                        raise ValueError('Неполный ответ локальной модели.')
                    choice = packet['choices'][0]
                    delta = choice.get('delta')
                    if not isinstance(delta,dict) or delta.get('tool_calls') or delta.get('function_call'):
                        raise ValueError('Модель предложила неподдерживаемое действие.')
                    if trace and (delta.get('reasoning_content') or delta.get('reasoning')):
                        trace.inference[-1]['reasoning_chunks']+=1
                        trace.inference[-1]['thinking_observed']=True
                    if piece:=visible.feed(delta.get('content') or ''):
                        if not started:
                            if not piece.strip():
                                continue
                            started=True
                            if plan.budget:
                                progress('', 'Генерация ответа')
                                piece=piece.lstrip('\r\n')
                        if trace:
                            if piece.strip():
                                trace.event('useful')
                                trace.token()
                        emit(piece)
                    if choice.get('finish_reason'):
                        if choice['finish_reason'] not in ('stop','length'):
                            raise ValueError('Модель не завершила ответ.')
                        complete = True
                    if choice.get('finish_reason')=='length' and started:
                        emit('\n\n[Достигнут лимит ответа]')
            if trace:
                trace.record(self.model,usage_packet)
                if cancelled():
                    trace.inference[-1]['state']='cancelled'
            if not cancelled():
                visible.finish()
            if complete and not started and not cancelled():
                raise ValueError('Модель не вернула текст ответа. Попробуй быстрый режим или сократи вопрос.')
            if not complete and not cancelled():
                raise RuntimeError('Модель прервала ответ. Повторите запрос.')
        return source
