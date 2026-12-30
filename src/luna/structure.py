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


def generate(client,model,messages,spec,*,factual=False):
    kind,count,width = spec
    n = count*width
    if n>64:
        raise ValueError('За один ответ можно проверить до 64 элементов.')
    unit = {'verse':'стихотворная строка','list':'пункт','sections':'раздел'}[kind]
    size = width if kind=='verse' and count>1 and count<=12 else n
    maximum = 68 if kind=='verse' else 220
    grammar = 'root ::= line'+(' "\\n" line'*(size-1))+'\n'
    grammar += r'line ::= [^ \t\r\n] [^\r\n]{1,'+str(maximum)+'}'
    if factual:
        grammar=grammar.split('line ::=')[0]+r'line ::= [А-ЯЁ] [А-Яа-яЁё ,«»()—–:;-]{12,185} "."'
    rows = []
    for block in range(n//size):
        instruction = f'\nОтветь по-русски ровно в {size} строк. В каждой строке один элемент ({unit}). Без нумерации, пустых строк и заголовка.'
        if size!=n:
            instruction += (f' Сейчас напиши ТОЛЬКО строфу {block+1} из {count}. '
                            'Продолжи сюжет, используй новые образы. Только стих, никаких пояснений.')
            if rows:
                instruction += '\nПредыдущая строфа (не повторяй её):\n'+'\n'.join(rows[-size:])
        request = messages[:-1]+[dict(role='user',content=messages[-1]['content']+instruction)]
        raw = complete(client,model,request,1800,grammar=grammar,temperature=.1 if factual else .52,seed=54+block,
                       repeat_penalty=1.04 if factual else 1.12,repeat_last_n=512,dry_multiplier=0 if factual else .9)
        rows.extend(raw.splitlines())
    if len(set(rows))<.7*len(rows):
        raise ValueError('Слишком много повторов в ответе. Попробуй уточнить тему.')
    return render(spec,rows)


def sentences(question):
    """Exact, short Russian prose only. Leave code, translations and quotations alone."""
    q = ' '.join(question.casefold().split())
    if not re.match(r'^(?:напиши|сочини|придумай|расскажи|опиши|объясни) ',q):
        return
    if re.search(r'[a-z«»"]|\b(?:не|переведи|код|английск\w*|французск\w*|немецк\w*)\b',q):
        return
    match = re.search(r'\bв (?:ровно )?(одном|двух|тр[её]х|четыр[её]х|пяти|[1-5]) предложени(?:и|ях)\b',q)
    if not match:
        return
    word = match[1].replace('ё','е')
    n = int(word) if word.isdigit() else ('одном','двух','трех','четырех','пяти').index(word)+1
    return 'root ::= '+(' " " '.join(['sentence']*n))+'\n'+(
        'sentence ::= [А-ЯЁ] [а-яёА-ЯЁ0-9 ,:—–«»()-]{2,160} [.!?]')


def format_options(question,*,compact=False):
    """Build the final user turn before measuring the context budget."""
    import os
    q=' '.join(question.casefold().replace('ё','е').split()).strip(' .!?')
    # Only bind an explicitly requested format. Do not force disclosure of
    # unknown personal data, guess a live value, or override a negated request.
    personal=re.search(r'\b(?:мо[йеияю]|моего|моей|моих|мне|меня|наш\w*|ваш\w*|'
                       r'пароль\w*|секрет\w*|пин-код\w*|контакт\w*|сосед\w*)\b',q)
    negated=re.search(r'\bне (?:отвечай|ответь|дай|только|нужно|надо|пиши|выводи)\b',q)
    temporal=re.search(r'\b(?:сегодня|сейчас|завтра|вчера)\b',q)
    if not (personal or negated or temporal):
        count=len(re.findall(r'\b(?:\d+|один|одна|одно|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять)\b',q))
        if re.search(r'[.!?,] (?:ответь )?только (?:одной )?цифрой$',q):
            return '',dict(grammar='root ::= [0-9]',temperature=0)
        if count>=2 and re.search(r'[.!?,] (?:ответь (?:только )?(?:целым )?числом|(?:дай |верни )?только (?:целое )?число)$',q):
            grammar='root ::= "-"? [0-9]{1,80} ([.,/] [0-9]{1,40})?'
            if 'целым числом' in q or 'целое число' in q:
                grammar='root ::= "-"? [0-9]{1,80}'
            return '',dict(grammar=grammar,temperature=0)
        if re.search(r'[.!?,] (?:(?:ответь |назови |напиши |дай )?только (?:именем|имя))(?: в именительном падеже)?$',q):
            return '',dict(grammar='root ::= [А-ЯЁA-Z] [а-яёА-ЯЁa-zA-Z-]{0,48}',temperature=0)
        if not compact and re.search(r'[.!?,] (?:ответь )?только (?:названием|название)$',q):
            return '\nНапиши само название без вводных слов и точки.',{}
    if (not (personal or negated) and re.search(r'\bодним словом\b',question,re.I)
            and not re.search(r'\bне (?:отвечай )?одним словом\b',question,re.I)):
        grammar='root ::= [а-яА-ЯёЁA-Za-z0-9] [а-яА-ЯёЁA-Za-z0-9-]{0,63}'
        suffix='' if compact else '\nДай прямой ответ одним словом без вступления и пунктуации.'
        if os.getenv('LUNA_SYNTHETIC')=='1':
            variant=os.getenv('LUNA_WORD_LAB')
            if variant=='1':
                suffix=''
            if variant=='language':
                suffix='\nЕсли не указан другой язык, ответь по-русски, без пунктуации.'
        return suffix,dict(grammar=grammar,temperature=0)
    if grammar:=sentences(question):
        return '\nНачни сразу с сути, пиши по-русски, без заголовка.',dict(grammar=grammar)
    return '',{}
