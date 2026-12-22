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
        carry = ''
        while raw := f.readline(WIDTH*4):
            if stop():
                raise InterruptedError
            if '\x00' in raw:
                raise ValueError('Это не текстовый файл.')
            # A bounded read can end inside a word. Finish the physical line
            # before applying paragraph boundaries or inserting a newline.
            text = carry + raw.rstrip('\n')
            carry = ''
            if pending and (HEADING.match(text) or len(pending)+len(text)+1>WIDTH):
                yield start,end,pending
                pending = ''
            while len(text)>WIDTH:
                cut = text.rfind(' ',WIDTH//2,WIDTH)
                cut = WIDTH if cut<0 else cut
                yield line,line,text[:cut]
                text = text[cut-96:]
            if not raw.endswith('\n') and len(raw)==WIDTH*4:
                carry = text
                continue
            if text.strip():
                if not pending:
                    start = line
                end = line
                pending = (pending+'\n'+text) if pending else text
            line += 1
        if carry.strip():
            yield line,line,carry
        if pending.strip():
            yield start,end,pending


def stamp(path):
    s = path.stat()
    if not path.is_file() or s.st_size>MAX_BYTES:
        raise ValueError('Выберите обычный TXT размером до 64 МиБ.')
    return f'{s.st_dev}:{s.st_ino}:{s.st_size}:{s.st_mtime_ns}:{s.st_ctime_ns}:4'


def ensure(db,path,stop,progress=lambda _:None):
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
        if row and row[1]==version and row[2] and db.execute(
                'SELECT count(*) FROM passages WHERE book=?',(row[0],)).fetchone()[0]==row[2]:
            progress('Читаю индекс…')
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
            if n%1000==0:
                progress(f'Индекс · {last} строчек')
        if not n:
            raise ValueError('В файле нет читаемого текста.')
        if stamp(path)!=version:
            raise ValueError('Документ изменился. Повторите запрос.')
        db.execute('UPDATE books SET stamp=?,n=? WHERE id=?',(version,n,key))
    return key,n


def identifiers(words):
    return {word for word in words if any(c.isdigit() for c in word)
            and any(c.isalpha() for c in word)}


def record_lines(row, codes):
    """Narrow a block only when every physical line is an independent coded record."""
    _,first,last,body = row
    if not codes or first==last:
        return []
    lines = body.splitlines()
    if len(lines)!=last-first+1:
        return []
    keys = [identifiers(terms(line)) for line in lines]
    if not all(keys):
        return []
    return [(f'строка {first+i}',line) for i,line in enumerate(lines) if codes & keys[i]]


def search(path,question,cache,stop,progress=lambda _:None):
    with closing(sqlite3.connect(cache or ':memory:',timeout=12)) as db:
        key,n = ensure(db,path,stop,progress)
        db.set_progress_handler(lambda:int(stop()),2000)
        base = 'SELECT seq,first,last,body FROM passages WHERE book=?'
        candidates = {}
        def take(seq):
            row = db.execute(base+' AND seq=?',(key,seq)).fetchone()
            if row:
                candidates[seq] = row
        query = question.casefold()
        target = re.search(r'\bстрок[аеуи]\s*№?\s*(\d+)\b',query)
        if target:
            number = int(target[1])
            rows = db.execute(base+' AND first<=? AND last>=? ORDER BY seq LIMIT 8',(key,number,number))
            selected = []
            for _,first,last,body in rows:
                lines = body.splitlines()
                if len(lines)==last-first+1:
                    selected.append((f'строка {number}',lines[number-first]))
                else:
                    selected.append((f'строки {first}–{last}',body))
            if not selected:
                raise ValueError('Нет текста на указанной строке.')
            return selected,n
        for pattern,seq in [('конце|конц[ау]|последн|финал',n-1),
                            ('середин',n//2),('начал|первой глав',0)]:
            if re.search(pattern,query):
                take(seq)
        overview = bool(OVERVIEW.search(question)) or classify(question)=='summary'
        words = sorted(terms(question),key=lambda w:(-len(w),w))[:32]
        codes = identifiers(words)
        if words:
            clause = ' OR '.join('"'+w+'"' for w in words)
            hits = db.execute(base+' AND passages MATCH ? ORDER BY rank LIMIT 24',(key,clause))
            found = list(hits)
            # Common words can fill the BM25 shortlist. Look up identifiers
            # directly so they cannot be displaced by unrelated short passages.
            if codes and not overview:
                exact = {}
                for code in sorted(codes):
                    matches = db.execute(base+' AND passages MATCH ? ORDER BY rank LIMIT 5',
                                         (key,'"'+code+'"'))
                    for row in matches:
                        if code in terms(row[3]):
                            exact[row[0]] = row
                if exact:
                    candidates.clear()
                    found = list(exact.values())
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
                if seq+1<n and not record_lines(candidates[seq],codes) and terms(body[-65:]) & set(words):
                    take(seq+1)
            if overview and candidates and not OVERVIEW.search(question):
                overview = False
        if not overview and not codes and n>1 and cache and (n<=256 or not candidates):
            from .semantic import order,LIMIT
            if n<=LIMIT:
                pool = list(db.execute(base+' ORDER BY seq',(key,)))
            else:
                pool = list(db.execute(base+' AND seq%?=0 ORDER BY seq LIMIT ?',(key,(n+LIMIT-1)//LIMIT,LIMIT)))
                pool = list(candidates.values())+pool[:LIMIT-len(candidates)]
            for idx in order(db,path,pool,question,stop,progress)[:1 if candidates else 3]:
                row = pool[idx]
                candidates.setdefault(row[0],row)
        if overview or not candidates:
            take(0)
            take(n-1)
            heads = [r[0] for r in db.execute('SELECT seq FROM passages WHERE book=? AND heading=1 ORDER BY seq',(key,))]
            for pool,count in ((heads,5),(range(n),7)):
                for i in range(min(count,len(pool))):
                    if len(candidates)<9:
                        take(pool[round(i*(len(pool)-1)/max(1,min(count,len(pool))-1))])
        selected = []
        for seq,first,last,body in candidates.values():
            records = record_lines(candidates[seq],codes) if n>1 and not overview else []
            if records:
                selected.extend(records)
                continue
            label = f'строка {first}' if first==last else f'строки {first}–{last}'
            selected.append((label,body))
        return selected,n
