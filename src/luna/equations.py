"""Exact, bounded algebra for explicit one-variable numerical equalities only."""
import ast
from fractions import Fraction
from math import isqrt
import re

# A polynomial is the tuple (constant, linear, quadratic). No complex arithmetic,
# unknown denominators, functions, evaluation of Python expressions or imports.
ZERO=Fraction()
ONE=Fraction(1)
X=(ZERO,ONE,ZERO)


def combine(left,right,op):
    if isinstance(op,(ast.Add,ast.Sub)):
        return tuple(a+b if isinstance(op,ast.Add) else a-b for a,b in zip(left,right))
    if isinstance(op,ast.Div):
        if right[1:]!=(0,0) or not right[0]:
            raise ValueError
        return tuple(a/right[0] for a in left)
    if isinstance(op,ast.Pow) and right==(2,0,0):
        return combine(left,left,ast.Mult())
    if not isinstance(op,ast.Mult):
        raise ValueError
    product=[ZERO]*5
    for i,a in enumerate(left):
        for j,b in enumerate(right):
            product[i+j]+=a*b
    if any(product[3:]):
        raise ValueError
    return tuple(product[:3])


def polynomial(text):
    text=text.strip().replace(',','.').replace('^','**').replace('²','**2')
    if re.search(r'/\s*\d+(?:\.\d+)?\s*[x(]|\d{41}|//',text):
        raise ValueError  # ambiguous implicit multiplication or unnecessary size
    text=re.sub(r'(?<=[0-9)])\s*(?=[x(])','*',text)
    tree=ast.parse(text,mode='eval').body
    if sum(1 for _ in ast.walk(tree))>80:
        raise ValueError

    def visit(node,depth=0):
        if depth>14:
            raise ValueError
        if isinstance(node,ast.Name) and node.id=='x':
            return X
        if isinstance(node,ast.Constant):
            return Fraction(ast.get_source_segment(text,node)),ZERO,ZERO
        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
            p=visit(node.operand,depth+1)
            return tuple(-a for a in p) if isinstance(node.op,ast.USub) else p
        if not isinstance(node,ast.BinOp):
            raise ValueError
        values=combine(visit(node.left,depth+1),visit(node.right,depth+1),node.op)
        if any(max(abs(a.numerator).bit_length(),a.denominator.bit_length())>1024 for a in values):
            raise ValueError
        return values

    return visit(tree)


def solve(q,only=False):
    if len(q)>220 or q.count('=')!=1:
        return
    prefix=re.match(r'^(?:реши(?: уравнение)?|уравнение|найди [xх]|чему равен [xх]|solve)[: ,]+',q)
    if prefix:
        q=q[prefix.end():]
    q=q.replace('х','x')
    if 'x' not in q or not re.fullmatch(r'[x0-9 .,+*^²=/()-]+',q) or not re.search('[0-9]',q):
        return
    if not prefix and not re.search(r'[*/+^²-]|[0-9]x',q):
        return  # a bare assignment such as x=12 is not a request
    try:
        left,right=(polynomial(part) for part in q.split('='))
        c,b,a=combine(left,right,ast.Sub())
        if not a and not b:
            return 'Подходит любое действительное число.' if not c else 'Решений нет.'
        if not a:
            roots=[-c/b]
        else:
            d=b*b-4*a*c
            if d<0:
                return 'Действительных корней нет.'
            n,m=isqrt(d.numerator),isqrt(d.denominator)
            if n*n!=d.numerator or m*m!=d.denominator:
                return  # leave symbolic or approximate answers to the model
            roots=sorted({(-b+sign*Fraction(n,m))/(2*a) for sign in (-1,1)})
        # Substitute all proposed roots back into both sides independently.
        if not all(left[0]+x*(left[1]+x*left[2])==right[0]+x*(right[1]+x*right[2]) for x in roots):
            return
        if only:
            return ', '.join(map(str,roots))
        if len(roots)==1:
            return f'x = {roots[0]}'
        return f'x₁ = {roots[0]}, x₂ = {roots[1]}'
    except (ValueError,SyntaxError,OverflowError,ZeroDivisionError,RecursionError):
        return
