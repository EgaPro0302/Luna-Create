"""Bounded response shapes for explicit Russian length constraints."""
import re
from .tools import complete

NUMBERS = {word:n for n,words in enumerate([
    '', 'один одна одного','два две двух','три трёх трех','четыре четырёх четырех',
    'пять пяти','шесть шести','семь семи','восемь восьми','девять девяти','десять десяти',
    'одиннадцать одиннадцати','двенадцать двенадцати']) for word in words.split()}


def shape(question):
    q = question.lower()
    if not re.search(r'\b(напиши|сочини|составь|создай|перечисли|предложи|дай|придумай|сделай|расскажи|стих\w*)\b',q):
        return
    def number(unit):
        match = re.search(r'\b(\d+|'+'|'.join(NUMBERS)+r')\s+(?:'+unit+r')\w*\b',q)
        if match:
            word = match[1]
            return int(word) if word.isdigit() else NUMBERS[word]
    count = number('четверостиш')
    if count:
        return 'verse',count,4
    count = number('строф')
    lines = number('строк|строч')
    if count:
        return 'verse',count,lines or 4
    if lines:
        return 'verse',1,lines
    for kind,unit in [('list','пункт'),('sections','раздел')]:
        if count:=number(unit):
            return kind,count,1


def render(spec, rows):
    kind,count,width = spec
    if (not isinstance(rows,list) or len(rows)!=count*width or
            not all(isinstance(s,str) and s.strip() and len(s.splitlines())==1 for s in rows)):
        raise ValueError('Модель нарушила требуемую структуру ответа.')
    rows = [s.strip() for s in rows]
    if kind=='verse':
        return '\n\n'.join('  \n'.join(rows[i:i+width]) for i in range(0,len(rows),width))
    if kind=='list':
        return '\n'.join(f'{i}. '+re.sub(r'^\d+[.)]\s*','',s) for i,s in enumerate(rows,1))
    return '\n\n'.join(f'## {i}\n\n{s}' for i,s in enumerate(rows,1))


def generate(client,model,messages,spec):
    kind,count,width = spec
    n = count*width
    if n>64:
        raise ValueError('За один ответ можно проверить до 64 элементов.')
    unit = {'verse':'стихотворная строка','list':'пункт','sections':'раздел'}[kind]
    size = width if kind=='verse' and count>1 and count<=12 else n
    maximum = 68 if kind=='verse' else 220
    grammar = 'root ::= line'+(' "\\n" line'*(size-1))+'\n'
    grammar += r'line ::= [^ \t\r\n] [^\r\n]{1,'+str(maximum)+'}'
    rows = []
    for block in range(n//size):
        instruction = f'\nОтветь по-русски ровно в {size} строк. В каждой строке один элемент ({unit}). Без нумерации, пустых строк и заголовка.'
        if size!=n:
            instruction += (f' Сейчас напиши ТОЛЬКО строфу {block+1} из {count}. '
                            'Продолжи сюжет, используй новые образы. Только стих, никаких пояснений.')
            if rows:
                instruction += '\nПредыдущая строфа (не повторяй её):\n'+'\n'.join(rows[-size:])
        request = messages[:-1]+[dict(role='user',content=messages[-1]['content']+instruction)]
        raw = complete(client,model,request,1800,grammar=grammar,temperature=.52,seed=54+block,
                       repeat_penalty=1.12,repeat_last_n=512,dry_multiplier=.9)
        rows.extend(raw.splitlines())
    if len(set(rows))<.7*len(rows):
        raise ValueError('Слишком много повторов в ответе. Попробуй уточнить тему.')
    return render(spec,rows)
