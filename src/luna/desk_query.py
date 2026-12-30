"""Shared, side-effect-free interpretation of desktop metadata requests."""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class Query:
    extension: str = ''
    deep: bool = False
    shallow: bool = False
    numbered: bool = False
    visual: bool = False
    metadata: bool = False
    blocked: bool = False
    conflict: bool = False
    desktop: bool = False

def parse(text):
    q = ' '.join(text.casefold().replace('ё','е').split()).strip(' !?')
    blocked = bool(re.search(r'без экрана|не (?:смотри|используй|захватывай) (?:на )?экран',q))
    if re.match(r'^(?:как |что такое |если |не |объясни )',q) and not q.startswith(('как называется','как называются')):
        return Query(blocked=blocked)
    if re.match(r'^(?:луна,? )?открой .*файл.*рабочем столе',q):
        q = q.replace('открой','назови',1)
    if re.search(r'\b(?:прочитай|открой|создай|скопируй|переименуй|запиши|удали|замени|сохрани|перемести|исправь)\b',q):
        return Query(blocked=blocked)
    m = re.search(r'(?<![\w.])(?:\*?\.)?(pdf|txt)\b(?!\.\w)|(?<![\w.])(docx?|xlsx?|csv|zip|png|jpe?g|md|json|log|py|go|rs|html|mp[34]|wav)(?=[- ]файл)',q)
    ext = (m[1] or m[2]) if m and not re.search(r'по названию|с именем',q) else ''
    if re.search(r'\b(?:найди файл|в папке|из папки)\s+\S+\.',q) and not re.search(r'\b(?:pdf|txt)[- ]файл',q):
        ext = ''
    deep = bool(re.search(r'включая (?:все )?подпапки|с подпапками|во? (?:всех )?(?:вложенных папках|подпапках)|рекурсивно',q))
    shallow = bool(re.search(r'без подпапок|только в этой папке|верхнего уровня',q))
    plural = re.search(r'\b(?:файлы|файлов|папки|папок|ярлыки|ярлыков|объекты|объектов)\b',q)
    numbered = 'нумерованн' in q or bool(plural and re.search(
        r'\b(?:по (?:расчету|счету|порядку)|пронумеруй|с нумерацией)\b',q)
        and re.search(r'рабочем столе|на столе|список|в папке',q)
        and not re.search(r'по названию|с именем|найди файл',q))
    spatial = re.search(r'справа|слева|углу|по рядам|расположени|значк|значок|иконк|на экране',q)
    visual = bool((ext or 'файл' in q or 'знач' in q or 'ярлык' in q) and
                  (spatial or re.search(r'\bвид(?:ен|на|но|ны|им\w*)\b',q)))
    desk = re.search(r'рабочем столе|на столе|в папке|в этой папке',q)
    listing = (desk and re.search(r'\b(?:файлы|файлов|папки|папок)\b',q)
               and re.search(r'\b(?:видишь|видите|можешь увидеть|ты находишь)\b',q)
               and not re.search(r'программ|приложени|открыт|снимк|скриншот|монитор',q))
    launchers = (desk and re.search(r'\bярлык(?:и|ов)\b',q)
                 and re.search(r'\b(?:какие|покажи|перечисли|назови|список|количество|сколько)\b',q)
                 and not re.search(r'\b(?:открыты|запущены|программы|создать|удалить)\b',q))
    object_count = desk and re.search(r'\b(?:сколько|количество)\b',q) and 'объект' in q
    metadata = bool(not visual and (numbered or listing or launchers or object_count or (ext and
        (desk or re.search(r'назови|покажи|найди|сколько|количество|перечисли|какие|по имени|из этих',q)))
        or desk and re.search(r'объект|файл|папк',q) and 'по имени' in q))
    conflict = bool(re.search(r'\bтолько (?:число|количество)\b',q) and
                    re.search(r'\b(?:назови|перечисли|покажи) (?:только )?(?:имена|названия)\b',q))
    return Query(ext,deep,shallow,numbered,visual,metadata,blocked,conflict,'рабочем столе' in q)
