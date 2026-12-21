"""Incremental, local TXT index. No model or network required."""
import codecs
import re
import sqlite3
from contextlib import closing
from .memory import terms
from .router import classify

MAX_BYTES = 64 * 1024**2
WIDTH = 620
HEADING = re.compile(r'^\s*(?:#{1,4}\s|(?:глава|раздел|часть|введение|заключение|итоги|приложение)\b)',re.I)
OVERVIEW = re.compile(r'о ч[её]м|перескаж|выдели глав|кратк.*содерж|изучи|резюме|обзор|основн.*мысл',re.I)


def encoding(path, stop):
    decoder = codecs.getincrementaldecoder('utf-8-sig')()
    with path.open('rb') as f:
        try:
            while data := f.read(65536):
                if stop():
                    raise InterruptedError
                if b'\x00' in data:
                    raise ValueError('Найден двоичный текст. Сохраните файл в UTF-8.')
                decoder.decode(data)
            decoder.decode(b'', final=True)
        except UnicodeDecodeError:
            return 'cp1251'
    return 'utf-8-sig'


def blocks(path, stop):
    """Bound even a single enormous line. Overlap split lines to retain boundary facts."""
    with path.open(encoding=encoding(path,stop)) as f:
        line = 1
        pending = ''
        start = end = 1
        while raw := f.readline(WIDTH*4):
            if stop():
                raise InterruptedError
            if '\x00' in raw:
                raise ValueError('Это не текстовый файл.')
            text = raw.rstrip('\n')
            if pending and (HEADING.match(text) or len(pending)+len(text)+1>WIDTH):
                yield start,end,pending
                pending = ''
            while len(text)>WIDTH:
                cut = text.rfind(' ',WIDTH//2,WIDTH)
                cut = WIDTH if cut<0 else cut
                yield line,line,text[:cut]
                text = text[cut-96:]
            if text.strip():
                if not pending:
                    start = line
                end = line
                pending = (pending+'\n'+text) if pending else text
            if raw.endswith('\n'):
                line += 1
            elif pending and len(raw)==WIDTH*4:
                # The next bounded read continues the same physical line.
                yield start,line,pending
                pending = pending[-96:]
                start = line
        if pending.strip():
            yield start,end,pending


def stamp(path):
    s = path.stat()
    if not path.is_file() or s.st_size>MAX_BYTES:
        raise ValueError('Выберите обычный TXT размером до 64 МиБ.')
    return f'{s.st_dev}:{s.st_ino}:{s.st_size}:{s.st_mtime_ns}:{s.st_ctime_ns}:2'


def ensure(db,path,stop):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS books(id INTEGER PRIMARY KEY,path TEXT UNIQUE,stamp TEXT,n INTEGER);
    CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(
        book UNINDEXED,seq UNINDEXED,first UNINDEXED,last UNINDEXED,
        heading UNINDEXED,body UNINDEXED,words);
    """)
    version = stamp(path)
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT id,stamp,n FROM books WHERE path=?',(str(path),)).fetchone()
        if row and row[1]==version:
            return row[0],row[2]
        if row:
            key = row[0]
            db.execute('DELETE FROM passages WHERE book=?',(key,))
        else:
            key = db.execute('INSERT INTO books(path) VALUES(?)',(str(path),)).lastrowid
        n = 0
        for first,last,body in blocks(path,stop):
            words = ' '.join(sorted(terms(body)))
            db.execute('INSERT INTO passages VALUES(?,?,?,?,?,?,?)',
                       (key,n,first,last,int(bool(HEADING.match(body))),body,words))
            n += 1
        if not n:
            raise ValueError('В файле нет читаемого текста.')
        if stamp(path)!=version:
            raise ValueError('Документ изменился. Повторите запрос.')
        db.execute('UPDATE books SET stamp=?,n=? WHERE id=?',(version,n,key))
    return key,n


def search(path,question,cache,stop):
    with closing(sqlite3.connect(cache or ':memory:',timeout=12)) as db:
        key,n = ensure(db,path,stop)
        db.set_progress_handler(lambda:int(stop()),2000)
        base = 'SELECT seq,first,last,body FROM passages WHERE book=?'
        candidates = {}
        def take(seq):
            row = db.execute(base+' AND seq=?',(key,seq)).fetchone()
            if row:
                candidates[seq] = row
        query = question.casefold()
        for pattern,seq in [('конце|конц[ау]|последн|финал',n-1),
                            ('середин',n//2),('начал|первой глав',0)]:
            if re.search(pattern,query):
                take(seq)
        overview = bool(OVERVIEW.search(question)) or classify(question)=='summary'
        words = sorted(terms(question),key=lambda w:(-len(w),w))[:32]
        if words:
            clause = ' OR '.join('"'+w+'"' for w in words)
            hits = db.execute(base+' AND passages MATCH ? ORDER BY rank LIMIT 24',(key,clause))
            found = list(hits)
            # Prefer passages answering several parts, then cover distinct search terms.
            remaining = set(words)
            while found and len(candidates)<5:
                best = max(found,key=lambda r:len(remaining & terms(r[3])))
                gain = remaining & terms(best[3])
                if not gain and candidates:
                    break
                candidates[best[0]] = best
                remaining -= gain
                found.remove(best)
            # If the question term ends the passage, include the continuation.
            for seq,_,_,body in list(candidates.values()):
                if seq+1<n and terms(body[-65:]) & set(words):
                    take(seq+1)
            if overview and candidates and not OVERVIEW.search(question):
                overview = False
        if overview or not candidates:
            take(0)
            take(n-1)
            heads = [r[0] for r in db.execute('SELECT seq FROM passages WHERE book=? AND heading=1 ORDER BY seq',(key,))]
            for pool,count in ((heads,5),(range(n),7)):
                for i in range(min(count,len(pool))):
                    if len(candidates)<9:
                        take(pool[round(i*(len(pool)-1)/max(1,min(count,len(pool))-1))])
        selected = []
        seen = set()
        for seq,first,last,body in candidates.values():
            if body in seen:
                continue
            seen.add(body)
            label = f'строка {first}' if first==last else f'строки {first}–{last}'
            lines = body.splitlines()
            if len(lines)>4 and len(set(lines))<len(lines)//2:
                body = '\n'.join(dict.fromkeys(lines))
            selected.append((label,body))
        return selected,n
