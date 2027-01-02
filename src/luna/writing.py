"""Parse explicit text operands before consulting a probabilistic planner."""
import re

from . import structure

QUOTES = {'«':'»','"':'"','„':'“','“':'”'}
# The same operand grammar applies to every direct file operation. Delimiters
# belong to syntax only around the entire operand. Never strip words from a
# quoted name or reinterpret the rest of the message as a second command.
STEM = r'[\w-]+(?: [\w-]+)*'
NAME = STEM+r'\.(?:txt|md|csv|json|log)'
DOCUMENT = STEM+r'\.(?:txt|md|csv|json|log|pdf|docx|xlsx)'


def filename(pattern):
    return '('+'|'.join([pattern]+[a+pattern+b for a,b in QUOTES.items()])+')'


def literal_name(token):
    return token[1:-1] if token[0] in QUOTES else token


TARGET = filename(NAME)
SOURCE = filename(DOCUMENT)
LABEL = r'(?:(?:файл|документ) )?'
GENITIVE = r'(?:(?:файла|документа) )?'
READ = re.compile(rf'(?:прочитай|прочти|покажи) (?:(?:текст|содержимое) (?:файла|документа) |{LABEL}){SOURCE}[.!]?',re.I)
SUMMARY = re.compile(rf'(?:перескажи|проанализируй|объясни) {LABEL}{SOURCE}(?: целиком| полностью)?[.!]?',re.I)
CREATE = re.compile(rf'(?:создай|создать) (?:на рабочем столе )?(?:файл )?{TARGET} (?:на рабочем столе )?и (?:запиши|напиши|помести)(?: туда| в него)?\s*:?\s+(.+)',re.I|re.S)
REPLACE = re.compile(rf'(?:замени|заменить) (?:его содержимое|содержимое {GENITIVE}{TARGET}|текст в н[её]м) на (.+)',re.I|re.S)
APPEND = re.compile(rf'(?:добавь|допиши)(?: в (?:конец {GENITIVE}|{LABEL}){TARGET}| в него)? (?:отдельной строкой|с новой строки|строку) (.+)',re.I|re.S)


FACTS=re.compile(r'(\d+|'+'|'.join(structure.NUMBERS)+r') (?:интересных )?факт(?:а|ов)? (?:о|об|про) (.+)',re.I)


def prepare(client, model, operand, cancelled):
    literal = re.match(r'дословно(?: *:)? ',operand,re.I)
    if literal:
        operand = operand[literal.end():]
    if operand[:1] in QUOTES:
        end = operand.rfind(QUOTES[operand[0]])
        if end<=0 or not re.fullmatch(r'(?:,? (?:но )?(?:пока )?не открывай)?[.!]?',operand[end+1:],re.I):
            raise ValueError('Уточни границы текста в кавычках.')
        return operand[1:end]
    if literal:
        return operand
    facts=FACTS.fullmatch(operand)
    if facts:
        count=facts[1].casefold()
        n=int(count) if count.isdigit() else structure.NUMBERS[count]
        if not 1<=n<=32:
            raise ValueError('Укажи от 1 до 32 фактов.')
        if cancelled():
            raise InterruptedError
        prompt=('Напиши '+operand+'. Каждый пункт — одно точное законченное предложение на русском языке. '
                'Опиши проверяемые признаки, устройство или процессы. Исключи советы, оценки, метафоры и повторы. '
                'Используй только общие знания без имён людей, ссылок, исследований, статистики и вводных слов.')
        result=structure.generate(client,model,[dict(role='user',content=prompt)],('list',n,1),factual=True)
        if cancelled():
            raise InterruptedError
        rows=[re.sub(r'^\d+[.)]\s*','',line).strip() for line in result.splitlines()]
        if not any(w[:4].casefold() in result.casefold() for w in re.findall(r'\w{4,}',facts[2])) and len(facts[2])>=4:
            raise ValueError('Не удалось подтвердить тему. Файл не изменён.')
        keys=[tuple(re.findall(r'[а-яёa-z0-9]+',s.casefold())) for s in rows]
        if len({tuple(sorted(key)) for key in keys}) != n or re.search(
                r'(?i)\b(?:следует|нужно|надо|необходимо|рекомендуется|желательно|по-моему|я считаю)\b',result):
            raise ValueError('Вместо разных фактов получились повторы или рекомендации. Файл не изменён.')
        if (re.search(r'[\u3400-\u9fff]',result) or len(set(keys))!=n or len(rows)!=n or any(len(set(k))<4 for k in keys)
                or re.search(r'(?i)</?think|\x00|\x60{3}|^вот факты|%|процент|по данным|\b(?:доказал|установил|показал|продемонстрировал)\w*\b|исследовани\w* (?:показ|доказ)',result)):
            raise ValueError('Не удалось подтвердить число разных фактов. Записи не было.')
        return result
    if not creative(operand):
        return operand
    spec = structure.shape('Напиши '+operand)
    if not spec:
        raise ValueError('Уточни число строк или пунктов либо укажи дословный текст в кавычках.')
    topic = re.search(r'\b(?:о|об|про)\s+([а-яёa-z]{3,})',operand,re.I)
    for attempt in range(3):
        if cancelled():
            raise InterruptedError
        prompt = ('Сочини ', 'Напиши только по-русски, без иностранных слов. Сочини ', 'Используй простые русские рифмы. Напиши ')[attempt]+operand
        result = structure.generate(client,model,[dict(role='user',content=prompt)],spec)
        lines = [s.strip() for s in result.splitlines() if s.strip()]
        keys = {re.sub(r'\W','',s.casefold()) for s in lines}
        if len(keys)!=spec[1]*spec[2] or '' in keys:
            continue
        if re.search(r'(?i)</?think|\x00|```|'+re.escape(operand),result):
            continue
        if spec[0]=='verse':
            if not re.search('[a-zA-Z]',operand) and re.search('[a-zA-Z]',result):
                continue
            if re.search(r"(?i)\b(\w+)\s+\1\b",result):
                continue
            if any(re.match(r'(?i)^(?:[-*#•]|\d+[.)]|стихотворение|вот |заголовок)',s) for s in lines):
                continue
            if topic and topic[1][:3].casefold() not in result.casefold():
                continue
            return '\n'.join(lines)
        return result
    raise ValueError('Не удалось подтвердить тему и структуру текста. Файл не изменён.')


def explicit(question,last):
    create=re.fullmatch(r'создай (?:на рабочем столе )?(?:новый )?(?:текстовый )?файл '
        r'(?:«([^«»]+)»|"([^"]+)")(?: на рабочем столе)? и (?:запиши|напиши|помести)'
        r'(?: туда| в него)?\s*:?\s+(.+)',question,re.I|re.S)
    if create:
        name=create[1] or create[2]
        if not re.fullmatch(STEM,name) and not re.fullmatch(NAME,name,re.I):
            raise ValueError('Укажи простое имя текстового файла без пути.')
        if '.' not in name:
            name+='.txt'
        operand=create[3]
        if re.search(r'мои заметки|экспорт|содержимое|скопируй|(?:,| и) (?:не |открой|удали|запусти)',operand,re.I):
            raise ValueError('Уточни текст и дополнительные действия отдельно.')
        return 'create_file',name,operand
    for pattern,tool in ((CREATE,'create_file'),(REPLACE,'write_file'),(APPEND,'append_file')):
        match = pattern.fullmatch(question)
        if match:
            if not (match[1] or last):
                raise ValueError('Укажи имя файла.')
            if tool=='create_file' and re.search(r'мои заметки|экспорт|содержимое|скопируй',match[2],re.I):
                return
            return tool,(literal_name(match[1]) if match[1] else last),match[2]


def creative(operand):
    if FACTS.fullmatch(operand):
        return True
    return bool(re.match(r'(?:сочини|придумай|составь|напиши|стих\w*|рассказ|эссе|письмо|историю|список|план)\b',operand,re.I))
