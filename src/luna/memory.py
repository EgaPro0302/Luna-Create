"""Only explicit user statements become durable facts. Never learn from generated replies."""
import json
from collections import Counter
import math
import re
import sqlite3

CATEGORIES = ('Обо мне', 'Предпочтения', 'Интересы', 'Проекты', 'Факты')
COMMAND = re.compile(r'^запомни(?:\s+что)?[,:\s]+(.+)', re.I | re.S)
STOP = set('что какой какая как меня мой мое моя мои мне это для где когда есть про тебе было уже наш назови помнишь напомни расскажи запомни пользователя или его нее'.split())


STOP.update('файл файле файла документ документа документе луна этом этот какие есть будет расскажи можно ответь пожалуйста'.split())


def terms(text):
    # Preserve the distinguishing suffix in order codes, names and model numbers.
    return {w if any(ch.isdigit() for ch in w) else w[:5] for w in re.findall(r'\w+', text.lower().replace('ё','е'))
            if w not in STOP and (len(w)>2 or w.isdigit())}


def save(db, category, text, key=None):
    text = text.strip()
    if not text or len(text)>1200 or category not in CATEGORIES:
        raise ValueError('Введите от 1 до 1200 символов и выберите категорию.')
    try:
        with db:
            if key is None:
                db.execute('INSERT OR IGNORE INTO facts(category,body) VALUES(?,?)',(category,text))
            else:
                db.execute('UPDATE facts SET category=?,body=?,updated=CURRENT_TIMESTAMP WHERE id=?',
                           (category,text,key))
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
        if COMMAND.match(text):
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
        WHERE chat=? AND role='user' AND id>? ORDER BY id""",(chat,cursor)).fetchall()
    with db:
        for start in range(0,len(rows)-5,6):
            batch = rows[start:start+6]
            db.execute('INSERT OR IGNORE INTO digests VALUES(?,?,?)',
                       (chat,batch[-1][0],json.dumps(digest(batch),ensure_ascii=False)))


def personal(db,question):
    rows = facts(db)
    keys = terms(question)
    if re.search('зовут|имя|обращай',question,re.I):
        keys.update({'имя','зовут','назыв'})
    tokens = [terms(cat+' '+body) for _,cat,body in rows]
    freq = Counter(w for words in tokens for w in words)
    scored = []
    for row,words in zip(rows,tokens):
        _,cat,body = row
        rank = sum(1+math.log((len(rows)+1)/(freq[w]+1)) for w in words & keys)
        if rank or cat in ('Обо мне','Предпочтения') or re.search('обо мне|что ты помнишь',question,re.I):
            scored.append((rank,f'{cat}: {body}'))
    return [text for _,text in sorted(scored,key=lambda x:-x[0])[:6]]


def recall(file, chat, question, previous=True):
    db = sqlite3.connect(file)
    try:
        for (key,) in db.execute('''SELECT chat FROM messages
                WHERE role='user' AND (chat=? OR ?) GROUP BY chat
                HAVING max(id)>coalesce((SELECT max(d.last_id) FROM digests d WHERE d.chat=messages.chat),0)
                AND count(*)>=6''',(chat,previous)).fetchall():
            summarize(db,key)
        keys = terms(question)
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
        for key,text in db.execute(f"""SELECT chat,body FROM messages WHERE {scope}
                AND role='user' ORDER BY id DESC LIMIT 3000""",args):
            if key==chat or text.casefold()==question.casefold() or COMMAND.match(text) or '?' in text:
                continue
            rank = score(text)
            if rank:
                candidates[text[:260]] = rank
        for text in sorted(candidates,key=candidates.get,reverse=True)[:3]:
            result.append('Ранее пользователь писал: '+text)
        summaries = []
        for key,body in db.execute(f'SELECT chat,body FROM digests WHERE {scope} ORDER BY last_id DESC LIMIT 200',args):
            data = json.loads(body)
            sections = data.get('разделы',{'Контекст':data.get('выдержки',[])})
            entries = [(score(t),label+': '+t) for label in ('Решение','Условие','Задача','Контекст','Вопрос')
                       for t in sections.get(label,[])]
            rank = max((n for n,_ in entries),default=0)
            if entries and (key==chat or rank):
                selected = [t for _,t in sorted(entries,key=lambda x:-x[0])[:5]]
                summaries.append((rank,'Сводка реплик пользователя. '+' / '.join(selected)))
        result.extend(t for _,t in sorted(summaries,key=lambda x:-x[0])[:2])
        return result
    finally:
        db.close()
