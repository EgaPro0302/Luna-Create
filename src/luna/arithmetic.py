"""Small exact arithmetic grammar. Never compile or execute user text."""
import ast
from fractions import Fraction
import operator
import re

SUPER = '⁰¹²³⁴⁵⁶⁷⁸⁹'
LIMIT = 12000
OPS = {ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,ast.Div:operator.truediv}


def parse_number(words):
    from .context import _NUMBERS
    numbers = {**_NUMBERS,'первой':1,'второй':2,'третьей':3,'четвертой':4,'пятой':5,
               'шестой':6,'седьмой':7,'восьмой':8,'девятой':9,'десятой':10,
               'тридцать':30,'сорок':40,'пятьдесят':50,'шестьдесят':60,'семьдесят':70,
               'восемьдесят':80,'девяносто':90,'сто':100,'двести':200,'триста':300,
               'четыреста':400,'пятьсот':500,'шестьсот':600,'семьсот':700,'восемьсот':800,'девятьсот':900}
    if words.isdecimal():
        return words
    total,ceiling = 0,1000
    for part in words.split():
        if part not in numbers:
            raise ValueError
        n = int(numbers[part])
        if n>=ceiling or total and not n:
            raise ValueError
        total += n
        ceiling = 100 if n>=100 else 10 if n>=20 else 0
    return str(total)


def calculate(expression):
    if len(expression)>512 or not re.fullmatch(r'[0-9+*/()., ^-]+',expression) or '//' in expression:
        raise ValueError
    expression = expression.replace('^','**').replace(',','.')
    if re.search(r'\b0[0-9]|[0-9]{201}',expression):
        raise ValueError
    tree = ast.parse(expression,mode='eval').body
    if sum(1 for _ in ast.walk(tree))>128:
        raise ValueError
    def visit(node,depth=0):
        if depth>20:
            raise ValueError
        if isinstance(node,ast.Constant):
            return Fraction(ast.get_source_segment(expression,node))
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            value = visit(node.operand,depth+1)
            return -value if isinstance(node.op,ast.USub) else value
        if not isinstance(node,ast.BinOp):
            raise ValueError
        left,right = visit(node.left,depth+1),visit(node.right,depth+1)
        if isinstance(node.op,ast.Pow):
            if right.denominator!=1 or abs(right)>10000 or not left and not right:
                raise ValueError
            bits = max(abs(left.numerator).bit_length(),left.denominator.bit_length())
            if bits*abs(right)>LIMIT:
                raise ValueError
            result = left**int(right)
        elif type(node.op) in OPS:
            result = OPS[type(node.op)](left,right)
        else:
            raise ValueError
        if max(result.numerator.bit_length(),result.denominator.bit_length())>LIMIT:
            raise ValueError
        return result
    return str(visit(tree))


def answer(text):
    from .context import normalize_numbers
    q = text.casefold().replace('ё','е').strip(' !?')
    only = 'только ответ' in q
    explain = 'объясни как в школе' in q
    q = re.sub(r'^(?:только ответ|объясни как в школе)[:, ]+|[, .]+(?:только ответ|объясни как в школе)$','',q)
    q = re.sub(r'^(?:а )?(?:сколько будет|сколько получится|вычисли|посчитай|реши)\s+','',q)
    q = normalize_numbers(q).replace('−','-').replace('×','*').replace('÷','/')
    q = re.sub(r'(?<=[0-9)])(['+SUPER+']+)',lambda m:'^'+m[1].translate(str.maketrans(SUPER,'0123456789')),q)
    q = re.sub(r'(?<=\d)[-‑–](?:й|ой|ей)(?= степени$)','',q)
    power = re.fullmatch(r'(\d+|[а-я]+) в (?:степени ([-0-9]+)|([0-9а-я ]+) степени)',q)
    try:
        root = re.fullmatch(r'(?:(?:квадратный )?корень из |√\s*)(\d{1,200}(?:/\d{1,200})?)',q)
        if root:
            from math import isqrt
            value=Fraction(root[1])
            n,d=isqrt(value.numerator),isqrt(value.denominator)
            if n*n!=value.numerator or d*d!=value.denominator:
                return 'Корень не выражается обыкновенной дробью.'
            result=str(Fraction(n,d))
            label='√'+(f'({root[1]})' if '/' in root[1] else root[1])
            return result if only else label+' = '+result
        if power:
            q = parse_number(power[1])+'^'+(power[2] or parse_number(power[3]))
        if not re.fullmatch(r'[0-9+*/()., ^-]+',q) or not re.search(r'[0-9]',q) or not re.search(r'[+*/^-]',q):
            return
        if re.fullmatch(r'\d{4}-\d{1,2}-\d{1,2}',q):
            return
        result = calculate(q)
        if only:
            return result
        label = q.replace('**','^')
        if explain and (m:=re.fullmatch(r'(\d+)\^(\d+)',label)) and 2<=int(m[2])<=10000:
            n = int(m[2])
            factors = ' × '.join(f'{m[1]}^{1<<i}' for i in reversed(range(n.bit_length())) if n & (1<<i))
            return f'Последовательно возводим основание в квадрат, получая степени 2, 4, 8 и далее. Перемножаем нужные степени.\n{label} = {factors}\nОтвет: {result}'
        if m:=re.fullmatch(r'(\d+)\^(\d+)',label):
            label=m[1]+m[2].translate(str.maketrans('0123456789',SUPER))
        return label+' = '+result
    except ZeroDivisionError:
        return 'На ноль делить нельзя.'
    except (ValueError,SyntaxError,OverflowError,RecursionError):
        return 'Проверь выражение, скобки и величину степени.'
