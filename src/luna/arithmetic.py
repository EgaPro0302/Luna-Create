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


# Only full, unambiguous questions go through this path. No document text,
# commands, code, or model-supplied expressions are ever executed.
DECIMAL = r'([-+]?\d{1,24}(?:[.,]\d{1,10})?)'
CLOCK = r'([01]?\d|2[0-3]):([0-5]\d)'


def quantities(q,only):
    if len(q)>180:
        return
    if m:=re.fullmatch(r'сколько минут (?:(?:пройдет|прошло|проходит|осталось) )?'
                       rf'(?:с|от|между) {CLOCK} (?:до|и) {CLOCK}',q):
        h1,m1,h2,m2=map(int,m.groups())
        minutes=((h2-h1)*60+m2-m1)%1440
        if not minutes:
            return 'Речь об одном моменте или о следующих сутках?'
        return str(minutes) if only else f'Разница в минутах — {minutes}.'
    if not re.search(r'%|процент|больше|меньше',q):
        return
    from decimal import Decimal,localcontext
    def value(text):
        return Decimal(text.replace(',','.'))
    if m:=re.fullmatch(r'(?:что|какое число) (больше|меньше)[:,]? '+DECIMAL+r' (?:или|и) '+DECIMAL,q):
        direction,a,b=m.groups()
        x,y=value(a),value(b)
        if x==y:
            return 'Числа равны.'
        larger,smaller=(a,b) if x>y else (b,a)
        chosen=larger if direction=='больше' else smaller
        return chosen if only else (f'{larger} > {smaller}' if direction=='больше' else f'{smaller} < {larger}')
    # Apply successive percentage changes to the current value. Match a
    # complete explicit calculation so natural-language side effects fall through.
    change = r'(увеличь|уменьши|повысь|снизь)'
    percent = r' на (\d{1,12}(?:[.,]\d{1,8})?) ?%'
    first = re.match(change+' '+DECIMAL+percent,q)
    if first:
        ops=[(first[1],first[3])]
        rest=q[first.end():]
        while rest and len(ops)<6:
            m=re.match(r'(?:, ?| )(?:а )?(?:затем |потом |и )?'+change+percent,rest)
            if not m:
                return
            ops.append(m.groups())
            rest=rest[m.end():]
        if rest:
            return
        x=Fraction(value(first[2]))
        for op,n in ops:
            sign=1 if op in ('увеличь','повысь') else -1
            x*=1+sign*Fraction(value(n))/100
        with localcontext() as ctx:
            ctx.prec=200
            text=format((Decimal(x.numerator)/Decimal(x.denominator)).normalize(),'f').replace('.',',') if x else '0'
        return text if only else f'Результат — {text}.'
    if m:=re.fullmatch(DECIMAL+r'(?: ?%| процент(?:а|ов)?) от '+DECIMAL,q):
        with localcontext() as ctx:
            ctx.prec=80  # At most 34 significant input digits per operand.
            result=value(m[1])*value(m[2])/100
            text=format(result.normalize(),'f').replace('.',',') if result else '0'
        return text if only else f'{m[1]}% от {m[2]} = {text}'


def answer(text):
    from .context import normalize_numbers
    q = text.casefold().replace('ё','е').strip(' !?').rstrip('.')
    short = re.search(r'[,.?! ]+(?:ответь (?:только )?(?:числом|цифрами)|(?:дай )?только (?:число|ответ))$',q)
    only = bool(short or 'только ответ' in q)
    if short:
        q=q[:short.start()]
    explain = 'объясни как в школе' in q
    q = re.sub(r'^(?:только ответ|объясни как в школе)[:, ]+|[, .]+(?:только ответ|объясни как в школе)$','',q)
    q = normalize_numbers(q).replace('−','-').replace('×','*').replace('÷','/')
    if '=' in q and not explain:
        from .equations import solve
        if result:=solve(q,only):
            return result
    q = re.sub(r'^(?:а )?(?:сколько будет|сколько получится|чему равно|чему равен|вычисли|посчитай|реши)\s+','',q)
    if result:=quantities(q,only):
        return result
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
