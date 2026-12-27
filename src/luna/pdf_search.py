"""Bounded page search on a fresh, authorized desktop PDF inventory."""
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from .documents import parts
from .file_tools import directory_root,inspect,regular,snapshot,stamp
from .memory import terms

REQUEST = re.compile(
    r'(?:у меня на (?:мо[её]м )?рабочем столе лежал pdf (?:про|о) (.+?)\. (?:найди|найди его)(?: и расскажи,? что там было)?'
    r'|найди (?:на (?:мо[её]м )?рабочем столе )?pdf (?:про|о) (.+?)(?: на (?:мо[её]м )?рабочем столе)?'
    r'|найди в мо[её]м pdf сведения о (.+))',re.I)


def search(engine,key,question,progress,cancelled):
    match = REQUEST.fullmatch(question.strip(' !?.'))
    if not match:
        return
    query = next(group for group in match.groups() if group)
    query = re.sub(r',? и (?:расскажи|объясни|скажи),? что (?:там|в н[её]м)(?: было| написано)?$','',query,flags=re.I)
    if 'рабочем столе' not in question.casefold() and not (
            engine.access and engine.desktop and engine.tool_root
            and Path(engine.tool_root)==engine.desktop.inventory.root
            and engine.access.allows(engine.tool_root,'read_file')
            and engine.access.allows(engine.tool_root,'list_directory')):
        engine.outcome='waiting'
        return 'Прикрепи нужный PDF или уточни, что искать на рабочем столе.'
    words = terms(query)
    if not words or len(query)>120:
        engine.outcome='waiting'
        return 'Уточни тему PDF.'
    if not engine.access or not engine.desktop:
        raise ValueError('Выбери рабочий стол и разреши чтение PDF.')
    root = engine.desktop.inventory.root
    generation = engine.access.generation
    def stopped():
        if cancelled():
            return True
        if (engine.access.generation!=generation or not engine.access.allows(root,'read_file')
                or not engine.access.allows(root,'list_directory')):
            raise ValueError('Для поиска нужны список и чтение рабочего стола.')
        return False

    engine.last_files.pop(key,None)
    engine.receipts.pop(key,None)
    if stopped():
        raise InterruptedError
    inventory = engine.desktop.inventory
    message = inventory.list('Покажи все файлы PDF на рабочем столе',stopped)
    if not inventory.trace['complete']:
        engine.outcome='partial'
        return message
    files = inventory.selection
    found = []
    incomplete = len(files)>12
    remaining = 80
    with TemporaryDirectory() as tmp:
        safe = Path(tmp)/'copy.pdf'
        for item in files[:12]:
            if stopped():
                raise InterruptedError
            if not remaining:
                incomplete = True
                break
            progress('','Проверяю содержимое PDF')
            try:
                with directory_root(root) as fd:
                    info = regular(fd,item.path)
                    if stamp(info)!=item.revision:
                        raise ValueError('Версия изменилась.')
                    safe.write_bytes(snapshot(fd,item.path,info))
                hits = []
                for label,text in parts(safe,stopped,lambda phase:progress('',phase)):
                    remaining -= 1
                    if stopped():
                        raise InterruptedError
                    if not text.strip() or '[OCR не распознал' in text:
                        incomplete = True
                    elif words<=terms(text):
                        flat = ' '.join(text.split())
                        fragments = []
                        for word in sorted(words)[:4]:
                            index = flat.casefold().replace('ё','е').find(word)
                            if index>=0 and not any(word in part.casefold() for part in fragments):
                                fragments.append(flat[max(0,index-50):index+140])
                        if fragments:
                            hits.append(label+' — '+' … '.join(fragments))
                    if not remaining:
                        incomplete = True
                        break
                if hits and inspect(root,item.path)==item.revision:
                    found.append((item,hits))
                elif hits:
                    incomplete = True
            except InterruptedError:
                raise
            except (OSError,ValueError):
                if stopped():
                    raise InterruptedError
                incomplete = True
    if stopped():
        raise InterruptedError
    if any(inspect(root,item.path)!=item.revision for item,_ in found):
        raise ValueError('Документ изменился. Повтори поиск.')
    engine.access.record('Поиск по страницам PDF',str(root),'Неполный поиск' if incomplete else 'Выполнено')
    result = []
    if incomplete:
        engine.outcome='partial'
    if len(found)>1:
        engine.outcome='waiting'
        result.append('Нашла несколько PDF. Какой из них нужен?')
    elif not found:
        result.append('На проверенных страницах совпадений нет.')
    for item,hits in found:
        result.append(item.path+'\n'+'\n'.join(hits[:3]))
    if len(found)==1:
        item = found[0][0]
        engine.receipts[key] = item
        engine.last_files[key] = item.path
        result.append('Чтобы посмотреть оригинал, скажи «Открой его».')
    if incomplete:
        result.append('Поиск неполный. Проверяю до 12 PDF, 20 МиБ на файл и 80 страниц суммарно. Некоторые страницы могли быть недоступны.')
    return '\n\n'.join(result)
