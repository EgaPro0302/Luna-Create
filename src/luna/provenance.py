"""Bind a complete turn to exact file revisions, never just display names."""
import json
from pathlib import Path


def revision(paths):
    result = {}
    for value in paths:
        path = Path(value).resolve(strict=True)
        s = path.stat()
        result[str(path)] = [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns]
    return result


# Upper bound on candidates, not a token estimate. The packer keeps whole
# pairs only and checks the actual rendered template against the context.
HISTORY_MESSAGES = 100


def history_for(db,chat):
    return [(role,body,source,json.loads(meta) if meta else None) for role,body,source,meta in
            db.execute("""SELECT role,body,source,meta FROM messages LEFT JOIN evidence
                ON messages.id=evidence.message WHERE chat=? ORDER BY id DESC LIMIT ?""",(chat,HISTORY_MESSAGES))][::-1]


def scoped(history,current):
    rows = []
    for i,row in enumerate(history):
        if not i or row[0]!='assistant' or history[i-1][0]!='user':
            continue
        if row[2] or history[i-1][2]:
            if not current or len(row)<4 or not row[3] or row[3]['files']!=current:
                continue
        rows.extend([history[i-1][:3],row[:3]])
    return rows


def preserve_codes(answer,extracts):
    """Repair only visually confusable letters in an unambiguous source identifier."""
    import re
    pattern = re.compile(r'\b(?=\w*\d)(?=\w*[A-Za-zА-Яа-я])\w{4,}\b')
    table = str.maketrans('АВЕКМНОРСТХаеорсух','ABEKMHOPCTXaeopcyx')
    codes = {}
    for _,_,text in extracts:
        for code in pattern.findall(text):
            codes.setdefault(code.translate(table),set()).add(code)
    def replace(m):
        matches = codes.get(m[0].translate(table),())
        return next(iter(matches)) if len(matches)==1 else m[0]
    return pattern.sub(replace,answer)


def complete_codes(answer,question,meta):
    import re
    answer = preserve_codes(answer,meta['extracts'])
    if re.search(r'\bвсе\s+(?:коды|идентификаторы)\b',question,re.I):
        lines = []
        for i,label,body in meta['extracts']:
            for code in re.findall(r'\b(?=\w*\d)(?=\w*[A-Za-zА-Яа-я])\w{4,}\b',body):
                if code not in answer:
                    lines.append(f"- {Path(meta['paths'][i]).name} · {label} — `{code}`")
        if lines:
            answer += '\n\nДополнительно в отрывках\n\n'+'\n'.join(dict.fromkeys(lines[:30]))
    return answer


def focus(paths,question):
    """Scope an explicit file request even if other files remain in the tray."""
    import re
    if len(paths)<2:
        return paths
    text=question.casefold()
    if re.search(r'\b(сравни\w*|сопостав\w*|различ\w*|оба|обоих|всех)\b',text):
        return paths
    named=[p for p in paths if re.search(r'(?<!\w)'+re.escape(Path(p).name.casefold())+r'(?!\w)',text)]
    if named:
        return named
    typed=[p for p in paths if re.search(r'\b'+re.escape(Path(p).suffix[1:].casefold())+r'\b',text)]
    if typed:
        return typed
    if re.search(r'\b(?:нов(?:ый|ом|ого)|последн(?:ий|ем|его)) (?:файл|документ|вложени)',text):
        return paths[-1:]
    return paths
