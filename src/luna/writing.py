"""Parse explicit text operands before consulting a probabilistic planner."""
import re

from . import structure

QUOTES = {'«':'»','"':'"','„':'“','“':'”'}
NAME = r'[\w-]+(?: [\w-]+)*\.(?:txt|md|csv|json|log)'
CREATE = re.compile(rf'(?:создай|создать) (?:на рабочем столе )?(?:файл )?({NAME}) (?:на рабочем столе )?и (?:запиши|напиши|помести)(?: туда| в него)?\s*:?\s+(.+)',re.I|re.S)
REPLACE = re.compile(rf'(?:замени|заменить) (?:его содержимое|содержимое (?:файла )?({NAME})|текст в н[её]м) на (.+)',re.I|re.S)
APPEND = re.compile(rf'(?:добавь|допиши)(?: в (?:конец )?({NAME})| в него)? (?:отдельной строкой|с новой строки|строку) (.+)',re.I|re.S)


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
    for pattern,tool in ((CREATE,'create_file'),(REPLACE,'write_file'),(APPEND,'append_file')):
        match = pattern.fullmatch(question)
        if match:
            if not (match[1] or last):
                raise ValueError('Укажи имя файла.')
            if tool=='create_file' and re.search(r'мои заметки|экспорт|содержимое|скопируй',match[2],re.I):
                return
            return tool,match[1] or last,match[2]


def creative(operand):
    return bool(re.match(r'(?:сочини|придумай|составь|напиши|стих\w*|рассказ|эссе|письмо|историю|список|план)\b',operand,re.I))
