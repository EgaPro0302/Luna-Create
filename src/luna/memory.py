"""Only explicit user statements become durable facts. Never learn from generated replies."""
import json
from collections import Counter
import math
import re
import sqlite3

CATEGORIES = ('Обо мне', 'Предпочтения', 'Интересы', 'Проекты', 'Задачи', 'Цели', 'События', 'Временные', 'Знания', 'Процессы', 'Факты')
COMMAND = re.compile(r'^запомни(?:\s+что)?[,:\s]+(.+)', re.I | re.S)
STOP = set('что какой какая как меня мой мое моя мои мне это для где когда есть про тебе было уже наш назови помнишь напомни расскажи запомни пользователя или его нее'.split())


STOP.update('файл файле файла документ документа документе луна этом этот какие есть будет расскажи можно ответь пожалуйста'.split())


SECRET = re.compile(
    r'\b(?:пароль|password|api[ _-]?key|ключ api|access[ _-]?token|токен доступа|код из смс)'
    r'(?:\s*[:=]\s*|\s+)(?:\S{4,})|(?:sk-[a-z0-9_-]{16,}|ghp_[a-z0-9]{20,}|'
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----)',re.I)


DIGIT = re.compile(r'\d')
WORD = re.compile(r'\w+')


def terms(text):
    # Preserve the distinguishing suffix in order codes, names and model numbers.
    return {w if DIGIT.search(w) else w[:5] for w in WORD.findall(text.lower().replace('ё','е'))
            if w not in STOP and (len(w)>2 or w.isdigit())}


def canonical(text):
    return ' '.join(text.casefold().split()).rstrip('.')


def slot(text):
    # Only replace unambiguous single-value statements.
    match = re.fullmatch(r'(меня зовут|моё имя|мое имя|мой любимый цвет|мой родной город)'
                         r'[: —-]+([а-яёa-z-]+)[.]?',canonical(text))
    if match:
        name = match[1]
        return 'имя' if name in ('меня зовут','моё имя','мое имя') else name


def remember(db,text,chat=None):
    text = text.strip()
    if not text or '?' in text or re.match(r'(может быть|возможно|наверное|кажется|если)\b',text,re.I):
        raise ValueError('Укажи подтверждённый факт после «Запомни:».')
    category = 'Факты'
    for pattern,kind in (
        ('знание|правило','Знания'),('процесс|алгоритм','Процессы'),('(?:моя )?цель','Цели'),('(?:важное )?событие','События'),('временно','Временные'),
        ('(?:моя |текущая )?задача|мне нужно|мне надо','Задачи'),
        ('(?:мой )?проект|работаю над','Проекты'),
        ('(?:я )?предпочитаю|мо[йяеё] любим|(?:я )?люблю','Предпочтения'),
        ('меня зовут|мо[её] имя|(?:я )?живу|мой родной город','Обо мне'),
        ('(?:я )?интересуюсь|мо[её] хобби','Интересы')):
        if re.match(pattern,text,re.I):
            category = kind
            break
    field = slot(text)
    if field and any(slot(body)==field and canonical(body)==canonical(text) for _,_,body in facts(db)):
        return category
    matches = [key for key,_,body in facts(db) if field and slot(body)==field]
    if len(matches)>1:
        raise ValueError('Есть несколько записей. Уточни их в разделе «Память».')
    save(db,category,text,matches[0] if matches else None,
         'Команда «Запомни»'+(f' · диалог №{chat}' if chat else ''))
    return category


def save(db, category, text, key=None, origin='Ручная запись'):
    text = text.strip()
    if not text or len(text)>1200 or category not in CATEGORIES:
        raise ValueError('Введите от 1 до 1200 символов и выберите категорию.')
    if SECRET.search(text):
        raise ValueError('Похоже на секрет. Убери пароль или ключ из записи памяти.')
    field = slot(text)
    for existing,_,body in facts(db):
        if existing!=key and canonical(body)==canonical(text):
            if key is None:
                return
            raise ValueError('Такая запись уже есть.')
        if existing!=key and field and slot(body)==field:
            raise ValueError('Для этого поля уже есть значение. Выбери запись для изменения.')
    try:
        with db:
            if key is None:
                key = db.execute('INSERT OR IGNORE INTO facts(category,body) VALUES(?,?)',(category,text)).lastrowid
            else:
                old = db.execute('SELECT category,body FROM facts WHERE id=?',(key,)).fetchone()
                if not old or old==(category,text):
                    return
                if not db.execute('SELECT 1 FROM fact_log WHERE fact=?',(key,)).fetchone():
                    db.execute('INSERT INTO fact_log(fact,category,body,origin) VALUES(?,?,?,?)',
                               (key,*old,'До обновления'))
                db.execute('UPDATE facts SET category=?,body=?,updated=CURRENT_TIMESTAMP WHERE id=?',
                           (category,text,key))
            db.execute('INSERT INTO fact_log(fact,category,body,origin) VALUES(?,?,?,?)',
                       (key,category,text,origin))
    except sqlite3.IntegrityError:
        raise ValueError('Такая запись уже есть.') from None


def facts(db, query=''):
    keys = terms(query)
    rows = db.execute('SELECT id,category,body FROM facts ORDER BY updated DESC,id DESC')
    return [r for r in rows if query.casefold() in (r[1]+' '+r[2]).casefold()
            or (keys and keys <= terms(r[1]+' '+r[2]))]


def digest(batch):
    # Extract the user's own sentences. Keep decisions and constraints with negation.
    sections = {}
    seen = set()
    for _,text,_ in reversed(batch):
        if COMMAND.match(text) or SECRET.search(text):
            continue
        for line in re.split(r'(?<=[.!?])\s+|\n+',text):
            line = line.strip()
            if not line or line.casefold() in seen:
                continue
            seen.add(line.casefold())
            if line.endswith('?'):
                kind = 'Вопрос'
            elif re.search(r'\b(решил|выбр|договор|утверд|оставл|использу)',line,re.I):
                kind = 'Решение'
            elif re.search(r'\b(нельзя|не |без |огранич|срок|бюджет|только)',line,re.I):
                kind = 'Условие'
            elif re.search(r'\b(нужно|задача|цель|хочу|план|сдела|надо)',line,re.I):
                kind = 'Задача'
            else:
                kind = 'Контекст'
            bucket = sections.setdefault(kind,[])
            if len(bucket)<3:
                bucket.append(line[:320]+('…' if len(line)>320 else ''))
    return {'диапазон':[batch[0][0],batch[-1][0]],'разделы':sections,
            'файлы':list(dict.fromkeys(s[:120] for _,_,s in batch if s))}


def summarize(db, chat):
    cursor = db.execute('SELECT COALESCE(max(last_id),0) FROM digests WHERE chat=?',(chat,)).fetchone()[0]
    rows = db.execute("""SELECT id,body,source FROM messages
        WHERE chat=? AND role='user' AND coalesce(source,'')='' AND id>? ORDER BY id""",(chat,cursor)).fetchall()
    with db:
        for start in range(0,len(rows)-5,6):
            batch = rows[start:start+6]
            db.execute('INSERT OR IGNORE INTO digests VALUES(?,?,?)',
                       (chat,batch[-1][0],json.dumps(digest(batch),ensure_ascii=False)))


def personal(db,question):
    rows = [row for row in facts(db) if not SECRET.search(row[2])]
    keys = terms(question)
    if re.search('зовут|имя|обращай',question,re.I):
        keys.update({'имя','зовут','назыв'})
    if re.search('задач|дела на|надо сделать',question,re.I):
        keys.add('задач')
    if re.search('предпоч|люблю|нравится',question,re.I):
        keys.update({'предп','люблю','любим'})
    tokens = [terms(cat+' '+body) for _,cat,body in rows]
    freq = Counter(w for words in tokens for w in words)
    scored = []
    for row,words in zip(rows,tokens):
        _,cat,body = row
        rank = sum(1+math.log((len(rows)+1)/(freq[w]+1)) for w in words & keys)
        if rank or (cat=='Предпочтения' and re.search('ответ|общени|обращай|говори',body,re.I)) or re.search('обо мне|что ты помнишь',question,re.I):
            scored.append((rank,f'{cat}: {body}'))
    return [text for _,text in sorted(scored,key=lambda x:-x[0])[:6]]


def recall(file, chat, question, previous=False):
    db = sqlite3.connect(file)
    try:
        for (key,) in db.execute('''SELECT chat FROM messages
                WHERE role='user' AND coalesce(source,'')='' AND (chat=? OR ?) GROUP BY chat
                HAVING max(id)>coalesce((SELECT max(d.last_id) FROM digests d WHERE d.chat=messages.chat),0)
                AND count(*)>=6''',(chat,previous)).fetchall():
            summarize(db,key)
        keys = terms(question)
        from functools import lru_cache
        @lru_cache(maxsize=3600)
        def score(t):
            return len(keys & terms(t))
        result = personal(db,question)
        if not previous:
            scope = 'chat=?'
            args = (chat,)
        else:
            scope,args = '1',()
        # Retrieve user quotes only. Exclude commands so edited facts cannot resurface.
        candidates = {}
        for (text,) in db.execute("""SELECT body FROM messages WHERE chat<>? AND ? AND length(body)<=2048
                AND role='user' AND coalesce(source,'')='' ORDER BY id DESC LIMIT 3000""",(chat,previous)):
            if text.casefold()==question.casefold() or COMMAND.match(text) or '?' in text:
                continue
            rank = score(text)
            if rank:
                candidates[text] = rank
        quotes = set()
        for text in sorted(candidates,key=candidates.get,reverse=True):
            if text[:260] in quotes or SECRET.search(text):
                continue
            quotes.add(text[:260])
            result.append('Ранее пользователь писал: '+text[:260])
            if len(quotes)==3:
                break
        summaries = []
        for key,body in db.execute(f'SELECT chat,body FROM digests WHERE {scope} ORDER BY last_id DESC LIMIT 200',args):
            data = json.loads(body)
            if data.get('файлы'):
                continue
            sections = data.get('разделы',{'Контекст':data.get('выдержки',[])})
            entries = []
            for label in ('Решение','Условие','Задача','Контекст','Вопрос'):
                for t in sections.get(label,[]):
                    relevance = score(t)
                    if (key==chat or label in ('Решение','Условие') or relevance) and not SECRET.search(t):
                        entries.append((relevance,label+': '+t))
            rank = max((n for n,_ in entries),default=0)
            if entries and (key==chat or rank):
                selected = [t for _,t in sorted(entries,key=lambda x:-x[0])[:5]]
                summaries.append((rank,'Сводка реплик пользователя. '+' / '.join(selected)))
        result.extend(t for _,t in sorted(summaries,key=lambda x:-x[0])[:2])
        return result
    finally:
        db.close()


def related(folder,query,cancelled):
    """Explicit search only. Never insert approximate matches into prompts."""
    from contextlib import closing
    from .semantic import encode
    if SECRET.search(query):
        raise ValueError('Убери секрет из поискового запроса.')
    with closing(sqlite3.connect((folder/'history.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        rows = [row for row in db.execute('SELECT id,category,body FROM facts ORDER BY updated DESC,id DESC LIMIT 64')
                if not SECRET.search(row[2])]
        if not rows:
            return 'В памяти нет доступных записей.'
        vectors = encode([query]+[r[2] for r in rows],cancelled)
        ranked = sorted(zip(vectors[1:]@vectors[0],rows),key=lambda pair:pair[0],reverse=True)
        lines = []
        for score,row in ranked:
            if cancelled():
                raise InterruptedError
            if score<.55 or len(lines)>=3:
                break
            if db.execute('SELECT 1 FROM facts WHERE id=? AND category=? AND body=?',row).fetchone():
                lines.append(f'{row[1]} · {row[2]}')
        if not lines:
            return 'Не нашла похожих записей среди последних 64.'
        return 'Похожие записи среди последних 64\n'+'\n'.join(lines)


def search_chats(folder,chat,topic,cancelled):
    """Return user quotes directly. The source tag keeps this turn out of prompts."""
    from contextlib import closing
    keys = terms(topic)
    if not keys or SECRET.search(topic):
        return 'Уточни тему без секретных данных.'
    hits = []
    with closing(sqlite3.connect((folder/'history.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        for (text,) in db.execute("""SELECT body FROM messages WHERE chat<>?
                AND role='user' AND coalesce(source,'')='' AND length(body)<=2048
                ORDER BY id DESC LIMIT 3000""",(chat,)):
            if cancelled():
                raise InterruptedError
            if not (SECRET.search(text) or COMMAND.match(text)) and keys <= terms(text[:400]):
                hits.append('«'+text[:400]+'»')
                if len(hits)==3:
                    break
    return 'Из прошлых диалогов\n'+'\n'.join(hits) if hits else 'В последних 3000 доступных репликах совпадений нет.'


def profile_summary(folder,access):
    """Only explicit facts and confirmed choices. No history or inferred claims."""
    from .choices26 import read,describe
    from pathlib import Path
    lines=[]
    file=Path(folder)/'history.sqlite3' if folder else None
    if file and file.is_file():
        db=sqlite3.connect(file.resolve().as_uri()+'?mode=ro',uri=True)
        try:
            lines=[cat+' · '+body for _,cat,body in facts(db) if not SECRET.search(body)]
        finally:
            db.close()
    if access:
        for key,row in read(access).items():
            if row['confirmed']:
                label=describe(key,row['value'])
                if not SECRET.search(label):
                    lines.append('Выбор · '+label)
    return '\n'.join(lines[:40]) or 'В этом профиле нет подтверждённых записей.'
