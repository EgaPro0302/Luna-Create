"""Plan a request inside one workspace. No global-search results enter this path."""
from .metrics import span
from dataclasses import dataclass
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .config import MODEL, LARGER_MODEL, available_models
from .memory import recall, terms, personal
from .provenance import focus, scoped


@dataclass(frozen=True)
class Request:
    intent: str
    paths: tuple
    reset: bool = False


def analyze(question, paths, history, mode='Авто'):
    q = question.casefold().strip()
    reset = bool(re.match(r'(новая тема|сменим тему|начн[её]м заново|забудь контекст)\b', q))
    chosen = focus(paths, question)
    compare = re.search(r'\b(сравни|сопостав|различ|отличи)', q)
    follow = re.match(r'(а (?:там|в н[её]м|дальше|что ещ[её]|почему)|продолж|подробнее|уточни|что дальше|поясни|разверни)', q)
    explicit = re.search(r'\b(файл|документ|вложени|текст|стр[.а]|таблиц|pdf|txt|docx|xlsx)',q)
    memory = re.search(r'что ты помнишь|как меня зовут|из памяти|мои предпочтения', q)
    if mode in ('Без файлов','Экран') or (mode=='Авто' and (
            reset or 'без файлов' in q or 'без документов' in q or
            (not explicit and (memory or re.fullmatch(r'(привет|спасибо|как дела|кто ты)[ !?.]*',q))))):
        chosen = []
    elif mode=='Все файлы':
        chosen = paths
    elif follow and not explicit and not compare and chosen==paths:
        last = history[-1] if history else ()
        if len(last)>3 and last[3]:
            previous = last[3]['paths']
            if all(str(p) in set(map(str,paths)) for p in previous):
                chosen = previous
    intent = next((name for condition,name in (
        (compare,'Сравнение'),(len(chosen)>1,'Несколько документов'),
        (follow,'Продолжение'),(chosen,'Документ'),(memory,'Память'),
        ('заметк' in q,'Заметки'),('проект' in q or 'задач' in q,'Проект'),
        (len(q)>350 or re.search('анализ|обоснуй|докажи|рассужд',q),'Анализ'))
        if condition),'Разговор')
    return Request(intent,tuple(chosen),reset)


def route(request, policy, default, warm=None):
    from .qwen35 import PROFILE
    # A Max workspace must never drop to a cheaper model behind the user's
    # back (including Auto comparisons). Engine.start owns the RAM checks.
    if policy!='Авто' or default==PROFILE:
        selected = default if policy=='Авто' else policy or default
        if selected not in available_models():
            raise ValueError('Модель недоступна. Выбери установленную модель в настройках проекта.')
        return selected
    from .config import profiles
    from .resources import memory,GIB
    choices = available_models()
    catalog = profiles()
    available = memory().get('MemAvailable',0)
    heavy = request.intent in ('Сравнение','Несколько документов','Анализ') or any(
        Path(p).stat().st_size>500_000 for p in request.paths)
    candidates = [m for m in choices if available>=catalog[m].ram*GIB]
    if not candidates:
        return choices[0]  # Engine.start checks RAM again and reports the minimum.
    if request.intent=='Сравнение' and not request.paths and LARGER_MODEL in candidates:
        return LARGER_MODEL
    if not heavy and warm==default and warm in candidates:
        return warm
    return candidates[-1] if heavy else candidates[0]


@span('history')
def context(folder, request, history, files, question, chat, previous, memory=True, notes=True):
    boundary = next((i for i in range(len(history)-1,-1,-1) if history[i][0]=='user'
                     and re.match(r'(новая тема|сменим тему|начн[её]м заново|забудь контекст)\b',history[i][1],re.I)),None)
    history = [] if request.reset else scoped(history[boundary or 0:],files)
    file = folder/'history.sqlite3'
    rows = []
    with closing(sqlite3.connect(file)) as db:
        if memory:
            if files or request.reset or boundary is not None:
                rows = personal(db,question)
            else:
                rows = recall(file,chat,question,False)
        if notes and request.intent=='Проект' and (folder/'project.json').is_file():
            from .projects import projects
            for path,name,desc in projects(folder.parent.parent):
                if path==folder:
                    rows.append(f'Активный проект «{name}» · {desc[:500]}')
                    break
        if notes and (not files or re.search('заметк|задач|проект',question,re.I)):
            keys = terms(question)
            matches = []
            for key,kind,title,body,due in db.execute("""
                    SELECT id,kind,title,substr(body,1,3000),due FROM materials
                    WHERE done=0 AND id NOT IN (SELECT material FROM organization WHERE archived=1)
                    ORDER BY id DESC"""):
                score = 3*len(keys & terms(title))+len(keys & terms(body[:3000]))
                if score or (kind=='Задача' and 'задач' in question.lower()):
                    matches.append((score, f'{kind} «{title}» {due}: {body[:600]}'))
            rows.extend(text for _,text in sorted(matches,key=lambda pair:-pair[0])[:3])
    return history,rows


def verify(text, meta):
    """Report only mechanically checkable discrepancies against the packed evidence."""
    snippets = meta['extracts']
    bodies = [' '.join(body.casefold().split()) for _,_,body in snippets]
    pages = {p for _,label,_ in snippets for p in re.findall(r'стр\. (\d+)',label)}
    warnings = []
    for quote in re.findall(r'«([^»]{8,})»|"([^"]{8,})"',text):
        phrase = ' '.join(''.join(quote).casefold().split())
        if not any(phrase in body for body in bodies):
            warnings.append('цитата не найдена дословно')
    for page in re.findall(r'\b(?:стр\.|страниц[аеуы])\s*(\d+)',text,re.I):
        if page not in pages:
            warnings.append('не подтверждена страница '+page)
    for name in re.findall(r'[\w.-]+\.(?:txt|pdf|docx|xlsx|md|csv|json|log)\b',text,re.I):
        if not any(name.casefold()==Path(p).name.casefold() for p in meta['paths']):
            warnings.append('неизвестный источник '+name)
    values = {}
    for i,_,body in snippets:
        for field,value in re.findall(r'(?im)^\s*(цена|сумма|итого|срок|дата|код)\s*[:=]\s*([^\n]{1,60})$',body):
            values.setdefault(field.lower(),{})[i] = value.strip()
    for field,items in values.items():
        if len(set(items.values()))>1:
            warnings.append(f'в источниках разные значения поля «{field}»')
    return '\n\n**Сверь с оригиналом** — '+', '.join(dict.fromkeys(warnings)) if warnings else ''


def missing_ids(question, groups):
    from .text_index import identifiers
    if not groups:
        return []
    for name,_,_ in groups:
        question = question.casefold().replace(Path(name).name.casefold(),'')
    wanted = {w for w in identifiers(terms(question)) if len(w)>=6 and sum(c.isdigit() for c in w)>=3}
    for _,rows,_ in groups:
        for label,text in rows:
            wanted -= terms(label+' '+text)
    return sorted(wanted)
