"""Bounded source inspection. Source text is parsed as data, never executed."""
import ast
from pathlib import Path
import re

from .file_tools import inspect,validate_root
from .review import MissingSource
from .pilot import Run,plan
from .task_state import Checkpoint,SUCCESS,FAILURE,UNKNOWN

PROJECT = re.compile(r'найди проект ([\w-]{1,64})',re.I)
FILE = re.compile(r'(открой|изучи|прочитай) (?:файл )?([\w-]{1,80}\.py)',re.I)
ALT = re.compile(r'(?:почему не работает|где обрабатывается|как работает) alt\s*\+\s*tab',re.I)
REVIEW = re.compile(r'(?:открой (?:мой )?|найди )проект ([\w-]{1,64}),? (?:посмотри, почему не работает|найди проблему с обработкой|изучи обработку|проверь обработку) alt\s*\+\s*tab(?:, и предложи исправление|, изучи код, определи причину, предложи исправление и проверь его)?',re.I)
MODULES = ('router.py','engine.py','desktop.py','pilot.py','windows.py','portal.py')


def evidence(sources):
    facts=[]
    for path,code,_ in sources:
        try:
            tree=ast.parse(code)
        except (SyntaxError,RecursionError,ValueError):
            facts.append(f'{path} — не удалось разобрать Python.')
            continue
        lines=[]
        for node in ast.walk(tree):
            if isinstance(node,ast.If) and isinstance(node.test,ast.Compare):
                # Report a literal mapping only when the condition is a simple equality.
                test=node.test
                if (len(test.ops)==1 and isinstance(test.ops[0],ast.Eq)
                        and isinstance(test.comparators[0],ast.Constant)
                        and test.comparators[0].value in ('alt-tab','Alt+Tab')
                        and isinstance(node.body[0],ast.Return)
                        and isinstance(node.body[0].value,ast.Constant)
                        and node.body[0].value.value not in ('alt-tab','Alt+Tab')):
                    lines.append((node.body[0].lineno,'ветка Alt+Tab возвращает другой литерал. Сверь его с контрактом получателя'))

            if isinstance(node,ast.Constant) and isinstance(node.value,str):
                if re.search(r'alt[ +\-]*tab|notifykeyboardkeycode',node.value,re.I):
                    lines.append((node.lineno,'маркер клавиатурной команды'))
            if isinstance(node,ast.Call):
                name=getattr(node.func,'attr',getattr(node.func,'id',''))
                if name in ('desktop_route','remote','effect','run','notify','active'):
                    lines.append((node.lineno,'вызов '+name))
        for number,label in sorted(set(lines))[:6]:
            facts.append(f'{path}:{number} — {label}')
        if not lines:
            facts.append(f'{path} — явных маркеров Alt+Tab не найдено.')
    result=['Проверены исходники','\n'.join(facts)]
    if any('другой литерал' in line for line in facts):
        result.append('Возможная причина — несовпадение команды с ожидаемым значением. '
                      'Предлагаю сверить возвращаемое значение и добавить тест маршрута без отправки клавиш. Дефект не воспроизведён.')
    elif any('маркер клавиатурной' in line for line in facts):
        result.append('Дефект не воспроизведён. Гипотеза — во время запроса разрешения меняется фокус. '
                      'Сверь идентификатор окна перед вводом и после переключения. '
                      'Проверка — сменить фокус во время подтверждения на двух тестовых окнах и убедиться, что ввод отменён.')
    else:
        result.append('Обработчик не установлен. Уточни модуль с реализацией переключения.')
    result.append('Проект не изменён. Запуск не выполнен.')
    return '\n\n'.join(result)


def dispatch(e,chat,question,progress,cancelled):
    text=question.strip(' .!?')
    project=PROJECT.fullmatch(text)
    file=FILE.fullmatch(text)
    single=REVIEW.fullmatch(text)
    skill=text.casefold() in ('навык обзор проекта','навык project')
    resume=text.casefold() in ('продолжи обзор проекта','проверь обзор проекта')
    if not (project or file or single or skill or resume or ALT.fullmatch(text)):
        return
    if not e.tool_root:
        raise ValueError('Выбери папку проекта и разреши поиск и чтение.')
    cp=Checkpoint(e,chat,'review')
    run=Run(e,progress,cancelled)
    root=validate_root(e.tool_root)
    if skill:
        from .skills import discover
        item=discover().get('project')
        if not item or item.tool!='project' or not e.access.settings().value('skills/project',True,type=bool):
            raise ValueError('Навык отключён или недоступен.')
    if project or single or skill:
        name=(project or single)[1] if project or single else root.name
        identity=run.call('project',name)
        cp.start('source-review',root=str(root),project=name,identity=identity,artifacts={},
                 restrictions=['read-only','no-execution'])
        cp.begin('project',False)
        cp.finish(SUCCESS,'waiting')
        if project:
            return 'Выбран проект '+name+'. Какой исходник изучить?'
    elif not cp.data:
        if file:
            return
        raise ValueError('Выбери проект в этом диалоге командой «Найди проект …».')
    state=cp.data
    name=state['project']
    def check():
        run.check()
        if str(root)!=state['root'] or run.call('project',name)!=state['identity']:
            raise ValueError('Папка проекта изменилась. Выбери проект заново.')
    check()
    if resume and state['steps'][-1]['effect'] and state['steps'][-1]['outcome']==UNKNOWN:
        return 'Открытие редактора не подтверждено. Повторного запуска не было. Можно продолжить анализ без редактора.'
    requested=file[2] if file else state.get('selected','router.py')
    modules=[requested] if file else list(dict.fromkeys([requested,*MODULES]))
    plan([('project',()),('read',('project',))]+([('editor',('read',))] if file and file[1].lower()=='открой' else []))
    sources=[]
    changed=False
    cp.begin('read',False,module=requested)
    try:
        for module in modules:
            try:
                path,code,revision=run.call('read',name,module)
            except ValueError as exc:
                if file or not isinstance(exc,MissingSource):
                    raise
                continue
            if sum(len(s[1].encode()) for s in sources)+len(code.encode())>1024**2:
                raise ValueError('Исходники превышают 1 МиБ. Уточни модуль.')
            sources.append((path,code,revision))
        if not sources:
            raise ValueError('Не найдены исходники пилота. Укажи Python-файл.')
        check()
        for path,_,revision in sources:
            if not e.access.allows(root,'read_file') or list(inspect(root,path))!=revision:
                raise ValueError('Исходник изменился. Повтори проверку.')
        versions={path:rev for path,_,rev in sources}
        changed=any(versions.get(path)!=rev for path,rev in state['artifacts'].items()) and not file
        if not file:
            answer=evidence(sources)
            run.check()
            for path,revision in versions.items():
                if not e.access.allows(root,'read_file') or list(inspect(root,path))!=revision:
                    raise ValueError('Исходник изменился при разборе. Повтори проверку.')
        state.update(artifacts=versions,selected=requested)
        cp.finish(SUCCESS,'waiting' if file else 'completed',count=len(sources))
    except InterruptedError:
        cp.finish(UNKNOWN,'paused',error='cancelled')
        raise
    except (ValueError,OSError) as exc:
        cp.finish(FAILURE,'waiting',error=type(exc).__name__)
        raise
    if file:
        path,_,revision=sources[0]
        if file[1].casefold()!='открой':
            return 'Проверен исходник · '+path
        cp.begin('editor',True,path=path)
        try:
            window=run.call('editor',path,revision)
        except (ValueError,OSError) as exc:
            cp.finish(UNKNOWN,'paused',error=type(exc).__name__)
            return 'Проверен '+path+'. Открытие не подтверждено. Можно продолжить анализ без редактора.'
        cp.finish(SUCCESS,'waiting',window=window['id'])
        return 'VS Code показывает имя '+Path(path).name+'. Проверен исходник · '+path
    run.check()
    return ('Исходники изменились. Предыдущие выводы требуют проверки.\n' if changed else '')+answer
