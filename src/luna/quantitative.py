"""Let Max translate an explicit, self-contained word problem into arithmetic.

The model only proposes a formula. No tools, file names, conversation excerpts
or actions are accepted from that proposal. Arithmetic stays in the existing
bounded evaluator. Checking operands does not prove the interpretation.
"""
from dataclasses import dataclass
from fractions import Fraction
import re

from .arithmetic import calculate
from .metrics import current,span

_FORM = re.compile(r'[.!?, ]+(?:(?:ответь|дай ответ) (?:только )?числом|(?:дай )?только (?:число|ответ))[.!? ]*$',re.I)
_LITERAL = re.compile(r'[0-9]+(?:[.,][0-9]+)?')
_RATE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:%|процент(?:а|ов)?\b)',re.I)
_FRACTIONS = ((r'половин[ауы]',2),(r'треть',3),(r'четверть',4))
_GRAMMAR = 'root ::= "?" | [0-9(] [0-9.()+*/-]{1,80}'


@dataclass(frozen=True)
class Problem:
    text: str
    operands: frozenset
    divisors: frozenset
    rates: frozenset
    amounts: frozenset

    @property
    def percent(self):
        return bool(self.rates)

    def prompt(self):
        return ('Составь одно арифметическое выражение для ответа. Не вычисляй. '
                'Используй числа задачи, скобки и знаки + - * /. '
                'Верни только выражение. Если данных не хватает, верни ?.\n'+self.text)


def parse(text):
    if len(text)>500 or '\n' in text:
        return
    ending=_FORM.search(text)
    if not ending:
        return
    statement=text[:ending.start()].strip()
    q=statement.casefold().replace('ё','е')
    if (not re.search(r'\bсколько\b',q) or not re.search(r'\d',q)
            or re.search(r'[:<>{}=#@/\\]|[a-z]|\b(?:я|у меня|мо\w{1,3}|сейчас|сегодня|было выше|из них в|'
                         r'прочитай|файл\w*|экран\w*|открой|выведи|запиши|замени|удали|сохрани|создай)\b',q)):
        return
    numbers=_LITERAL.findall(q)
    if not 1<=len(numbers)<=6 or any(len(n)>10 for n in numbers):
        return
    fractions=set()
    for pattern,denominator in _FRACTIONS:
        if re.search(r'\b'+pattern+r'\b',q):
            statement=re.sub(r'\b'+pattern+r'\b',f'1/{denominator}',statement,flags=re.I)
            fractions.add(denominator)
    rates=frozenset(Fraction(n.replace(',','.')) for n in _RATE.findall(q))
    amounts=frozenset(Fraction(n.replace(',','.')) for n in _LITERAL.findall(_RATE.sub('',q)))
    if ('%' in q or 'процент' in q) and (not rates or not amounts):
        return
    percent=bool(rates)
    if not fractions and not percent and not (len(numbers)>1 and re.search(
            r'остал|всего|итого|потрат|добавил|раздал|купил|продал|прибав|уменьш|увелич|поровну|пополам|кажд',q)):
        return
    if re.search(r'\b(?:вдвое|пополам)\b',q):
        fractions.add(2)
    return Problem(statement,frozenset(Fraction(n.replace(',','.')) for n in numbers),frozenset(fractions),rates,amounts)


def evaluate(problem,formula):
    """Use literal values from the question, plus fractions and percentage scale."""
    if len(formula)>81 or not re.fullmatch(r'[0-9().+*/-]+',formula) or '**' in formula or '//' in formula:
        return
    if not re.search(r'[+*/-]',formula):
        return
    try:
        values={Fraction(n) for n in _LITERAL.findall(formula)}
        allowed=set(problem.operands)|set(problem.divisors)
        # 20% may appear in a formula as 20/100, 0.2, 0.8 or 1.2.
        # Admit only decimal factors derived from a rate in the question.
        if problem.percent:
            allowed.add(100)
            for n in problem.rates:
                factors={n/100,1-n/100,1+n/100}
                allowed.update(factors)
                if not ((n in values and 100 in values) or (values-problem.amounts)&factors):
                    return
        if problem.percent or problem.divisors:
            allowed.add(1)
        if not problem.amounts<=values<=allowed or not problem.divisors<=values:
            return
        return calculate(formula)
    except (SyntaxError,ValueError,ZeroDivisionError,OverflowError,RecursionError):
        return


def solve(client,engine,question,cancelled,status,progress):
    from .context import build
    from .tools import complete
    problem=parse(question)
    if not problem:
        return
    progress('','Составляю выражение')
    messages,used,_=build(client,engine.limit,[],problem.prompt(),[],[],cancelled,96)
    status(used)
    formula=complete(client,engine.model,messages,96,grammar=_GRAMMAR,temperature=0,seed=42)
    if cancelled():
        raise InterruptedError
    with span('local_arithmetic'):
        result=evaluate(problem,formula)
    if trace:=current.get():
        trace.route='max_expression' if result is not None else 'expression_rejected'
    return result
