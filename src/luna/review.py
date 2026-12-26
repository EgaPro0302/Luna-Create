"""Explicit project review. No commands or permissions are inferred from source text."""
import os
from pathlib import Path
import re
from time import monotonic
from .file_tools import components,directory_root,directory,regular,snapshot,stamp,inspect,validate_root
from .memory import SECRET

REQUEST = re.compile(
    r'(?:(открой (?:vs code|vscode)),? (?:затем )?)?найди проект ([\w-]{1,64}),? '
    r'(?:открой|найди|прочитай) файл ([\w-]{1,80}\.(?:py|go|rs|js|ts|cpp|h|md|txt))'
    r'(?:,? и |, )?(?:посмотри|проверь|объясни|проанализируй),? (.{3,800})',re.I)


class MissingSource(ValueError):
    pass


def locate(fd,name,check):
    """Search a single selected project. Fail closed on ambiguity or incomplete walks."""
    found = []
    remaining = 5000
    def walk(parent,prefix):
        nonlocal remaining
        with os.scandir(parent) as it:
            for entry in it:
                remaining -= 1
                if remaining<0:
                    raise ValueError('Слишком большой проект. Выбери вложенную папку.')
                if entry.name.startswith('.') or entry.is_symlink():
                    continue
                if remaining%32==0:
                    check()
                components(entry.name)
                path = prefix+[entry.name]
                if entry.is_dir(follow_symlinks=False):
                    if len(path)>8:
                        raise ValueError('Слишком глубокое дерево проекта. Уточни папку.')
                    with directory(parent,[entry.name]) as child:
                        walk(child,path)
                elif entry.name==name:
                    regular(parent,entry.name)
                    found.append(path)
                    if len(found)>1:
                        raise ValueError('В проекте несколько файлов с таким именем. Прикрепи нужный.')
    walk(fd,[])
    if not found:
        raise MissingSource('Файл не найден в выбранном проекте.')
    return found[0]


def prepare(engine,match,progress,cancelled):
    root = validate_root(engine.tool_root)
    access = engine.access
    generation = access.generation
    deadline = monotonic()+30
    editor,project,name,question = match.groups()
    if editor and (not engine.desktop or access.blocked('control') or not os.access('/usr/bin/code',os.X_OK)):
        raise ValueError('Нет доступа к VS Code. Для анализа без запуска начни запрос с «Найди проект».')
    def check():
        if cancelled():
            raise InterruptedError
        if monotonic()>deadline:
            raise ValueError('Истекло время поиска и открытия файла.')
        if generation!=access.generation or not all(access.allows(root,t) for t in ('search_files','read_file')):
            raise ValueError('Разреши поиск и чтение в папке проектов.')
    check()
    state = 'Не завершено'
    try:
        progress('','Поиск проекта и файла')
        prefix = [] if root.name==project else components(project)
        with directory_root(root) as base, directory(base,prefix) as fd:
            parts = locate(fd,name,check)
            path = '/'.join(prefix+parts)
            with directory(fd,parts[:-1]) as parent:
                info = regular(parent,name)
                if info.st_size>512*1024:
                    raise ValueError('Для большого исходника используй вложение.')
                check()
                code = snapshot(parent,name,info).decode('utf-8-sig')
        if not code.strip() or '\x00' in code:
            raise ValueError('Нужен непустой текстовый исходник.')
        if SECRET.search(code):
            raise ValueError('В исходнике возможен секрет. Удали его из копии перед анализом.')
        def unchanged():
            check()
            if inspect(root,path)!=stamp(info):
                raise ValueError('Исходник изменился. Повтори анализ.')
        unchanged()
        if editor:
            progress('','Открытие документа в VS Code')
            engine.desktop.controller.open_code(root/path,unchanged,cancelled)
        unchanged()
        state = 'Исходник проверен'
        return root/path,code,question,stamp(info)
    except InterruptedError:
        raise
    except (OSError,UnicodeError) as exc:
        raise ValueError('Не удалось прочитать проект. Проверь имя папки, права и кодировку UTF-8.') from exc
    finally:
        access.record('Проверка исходника',name,state)
