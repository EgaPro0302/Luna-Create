"""Only explicit user statements become durable facts. Never learn from generated replies."""
import json
from collections import Counter
import re
import sqlite3

CATEGORIES = ('Обо мне', 'Предпочтения', 'Интересы', 'Проекты', 'Факты')
COMMAND = re.compile(r'^запомни(?:\s+что)?[,:\s]+(.+)', re.I | re.S)
STOP = set('что какой какая как меня мой мое моя мои мне это для где когда есть про тебе было уже наш назови помнишь напомни расскажи запомни пользователя или его нее'.split())


def terms(text):
    return {w[:5] for w in re.findall(r'\w+', text.lower().replace('ё','е'))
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


def summarize(db, chat):
    cursor = db.execute('SELECT COALESCE(max(last_id),0) FROM digests WHERE chat=?',(chat,)).fetchone()[0]
    rows = db.execute("""SELECT id,body,source FROM messages
        WHERE chat=? AND role='user' AND id>? ORDER BY id""",(chat,cursor)).fetchall()
    with db:
        for start in range(0,len(rows)-5,6):
            batch = rows[start:start+6]
            quotes = [t[:180] for _,t,_ in batch if not COMMAND.match(t)]
            words = Counter(w for q in quotes for w in re.findall(r'\w{4,}',q.lower()) if w not in STOP)
            summary = {'темы':[w for w,_ in words.most_common(5)], 'выдержки':quotes,
                       'файлы':list(dict.fromkeys(s[:120] for _,_,s in batch if s))}
            db.execute('INSERT OR IGNORE INTO digests VALUES(?,?,?)',
                       (chat,batch[-1][0],json.dumps(summary,ensure_ascii=False)))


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
        saved = sorted(facts(db),key=lambda r:score(r[2]),reverse=True)
        result = [f'{cat}: {text}' for _,cat,text in saved[:6]]
        if not previous:
            scope = 'chat=?'
            args = (chat,)
        else:
            scope,args = '1',()
        # Retrieve user quotes only. Exclude commands so edited facts cannot resurface.
        candidates = {}
        for key,text in db.execute(f"""SELECT chat,body FROM messages WHERE {scope}
                AND role='user' ORDER BY id DESC LIMIT 3000""",args):
            if key==chat or COMMAND.match(text) or '?' in text:
                continue
            rank = score(text)
            if rank:
                candidates[text[:260]] = rank
        for text in sorted(candidates,key=candidates.get,reverse=True)[:3]:
            result.append('Ранее пользователь писал: '+text)
        summaries = []
        for key,body in db.execute(f'SELECT chat,body FROM digests WHERE {scope} ORDER BY last_id DESC LIMIT 200',args):
            data = json.loads(body)
            rank = score(' '.join(data['выдержки']))
            if key==chat or rank:
                selected = sorted(data['выдержки'],key=score,reverse=True)[:3]
                summaries.append((rank, 'Сводка реплик пользователя. Темы: '+', '.join(data['темы'])+
                                  '. Выдержки: '+' / '.join(selected)+' Файлы: '+', '.join(data['файлы'])))
        result.extend(t for _,t in sorted(summaries,key=lambda x:-x[0])[:2])
        return result
    finally:
        db.close()
