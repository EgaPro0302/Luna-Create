"""Bounded, create-only local plans. No generated code or commands are executed."""
import hashlib
import json
import os
import re
from time import perf_counter

from .file_tools import directory, directory_root, regular, snapshot, validate_root
from .tools import run_file

FILES = {
    'go.mod': 'module example.org/api\n\ngo 1.22\n',
    'cmd/api/main.go': '''package main

import (
	"log"
	"net/http"
)

func main() {
	http.HandleFunc("GET /health", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	})
	log.Fatal(http.ListenAndServe("127.0.0.1:8080", nil))
}
''',
    'README.md': '''# Go API

Нужен Go 1.22 или новее. Из корня проекта запусти `go run ./cmd/api`.
Запрос `GET http://127.0.0.1:8080/health` возвращает `{"status":"ok"}`.
Для остановки нажми Ctrl+C.
''',
}
DIRS = ('','cmd','cmd/api')


def target(question):
    q = ' '.join(question.split()).strip(' .!')
    match = re.fullmatch(
        r'создай (?:папку для проекта,? (?:создай в ней |сделай )?структуру |проект |структуру )'
        r'go api(?: (?:в папке |с именем )?«?([a-z0-9_-]{1,64})»?)?'
        r'(?:,? и добавь| с) readme(?:\.md)?',q,re.I)
    if match:
        return match[1] or 'go-api', FILES, DIRS
    # Parse a complete manifest before making any change. Quoted values stay literal.
    header = re.match(r'создай папку (?:«([\w -]{1,64})»|([\w-]{1,64}))(?:,? затем|,? и|,|:)\s*'
                      r'(?:создай |добавь )?(?:в ней |в нее |в неё )?файлы? ',question.strip(),re.I)
    if not header:
        return
    name = (header[1] or header[2]).strip()
    files = {}
    rest = question.strip()[header.end():]
    if not name or len(question)>24000:
        raise ValueError('Уточни имя папки и сократи запрос.')
    while rest:
        entry = re.match(r'([\w-]{1,80}\.(?:md|txt|log|csv|json))\s*(?:с текстом|со строкой|:|—)?\s*«([^«»]*)»',rest,re.I)
        if not entry:
            raise ValueError('Укажи имя и текст каждого файла, например plan.md «План».')
        path,value = entry.groups()
        if path in files or len(value)>8192:
            raise ValueError('Проверь повторяющиеся имена и размер текста.')
        if path.lower().endswith('.json'):
            try:
                json.loads(value)
            except (ValueError,RecursionError):
                raise ValueError('Не удалось проверить JSON в '+path+'.') from None
        files[path] = value
        rest = rest[entry.end():].strip()
        if rest in ('','.','!'):
            break
        sep = re.match(r'(?:,|;|и\b)\s*(?:затем )?(?:создай |добавь )?(?:файл )?',rest,re.I)
        if not sep or not rest[sep.end():]:
            raise ValueError('Уточни порядок файлов. Запись не начата.')
        rest = rest[sep.end():]
    return name,files,('',)


def build(engine,chat,manifest,progress,cancelled):
    name, files, dirs = manifest
    root = validate_root(engine.tool_root)
    access = engine.access
    if not access or not all(access.allows(root,t) for t in ('create_directory','create_file','read_file')):
        raise ValueError('Для проекта разреши чтение и запись в выбранной папке.')
    deadline = perf_counter()+30
    generation = access.generation
    prefs = access.settings()
    key = 'plans/'+hashlib.sha256(repr((engine.folder,chat,root,name,files)).encode()).hexdigest()
    plan = [*dirs,*files]

    def check():
        if cancelled():
            raise InterruptedError
        if perf_counter()>deadline:
            raise ValueError('Истекло время плана. Повтори запрос для проверки и продолжения.')
        if generation!=access.generation or not all(access.allows(root,t) for t in ('create_file','read_file')):
            raise ValueError('Доступ изменился. План остановлен.')

    def identity(fd):
        s = os.fstat(fd)
        return f'{s.st_dev}:{s.st_ino}'

    def guard():
        check()
        if part:
            with directory_root(root) as current, directory(current,[name]) as project:
                if identity(project)!=prefs.value(key):
                    raise ValueError('Папка проекта изменилась.')

    def verify(base,part):
        with directory(base,[name]) as project:
            if identity(project)!=prefs.value(key):
                raise ValueError('Папка уже существует или заменена. Выбери другое имя проекта.')
            if part in dirs:
                with directory(project,part.split('/') if part else []):
                    return
            *parents,file = part.split('/')
            with directory(project,parents) as folder:
                info = regular(folder,file)
                if info.st_size!=len(files[part].encode()) or snapshot(folder,file,info)!=files[part].encode():
                    raise ValueError('Содержимое изменилось. Проверь '+part+'. Перезаписи не было.')

    if not files:
        raise ValueError('Укажи хотя бы один файл.')
    if len(plan)>12:
        raise ValueError('Слишком много шагов.')
    try:
        with directory_root(root) as base:
            for i,part in enumerate(plan,1):
                check()
                path = name+('/'+part if part else '')
                progress('',f'Шаг {i}/{len(plan)} · '+(part or name))
                try:
                    verify(base,part)
                except FileNotFoundError:
                    tool = 'create_directory' if part in dirs else 'create_file'
                    run_file(engine,tool,path,files.get(part,''),cancelled,progress,
                             template=part if files is FILES else None,plan_guard=guard)
                    if not part:
                        with directory(base,[name]) as new:
                            prefs.setValue(key,identity(new))
                            prefs.sync()
                    verify(base,part)
            progress('','Проверка проекта')
            with directory_root(root) as current:
                for part in plan:
                    check()
                    verify(current,part)
            prefs.remove(key)
            prefs.sync()
    except InterruptedError:
        raise
    except OSError as exc:
        raise ValueError('Не удалось проверить проект. Проверь доступ и пути. Созданные файлы сохранены.') from exc
    return f'Проект проверен · {root/name}\n'+'\n'.join(files)


def recheck(engine,manifest,cancelled):
    """Reopen generated files for comparison. Never repair during verification."""
    name,files,_ = manifest
    root = validate_root(engine.tool_root)
    with directory_root(root) as base:
        for path,expected in files.items():
            if cancelled():
                raise InterruptedError
            if not engine.access.allows(root,'read_file'):
                raise ValueError('Нет доступа для проверки.')
            *parents,leaf = path.split('/')
            try:
                with directory(base,[name,*parents]) as fd:
                    info = regular(fd,leaf)
                    if info.st_size!=len(expected.encode()) or snapshot(fd,leaf,info)!=expected.encode():
                        raise ValueError('Содержимое изменилось · '+path)
            except OSError as exc:
                raise ValueError('Не удалось проверить '+path) from exc
    engine.access.record('Повторная проверка',name,'Выполнено')
    return f'Содержимое проверено · {name} · файлов {len(files)}'
