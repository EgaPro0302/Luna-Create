"""Exact answers for explicit numeric Python expression questions.

Only a small grammar of literal integers and bounded, flat collections. No
execution, imports from the input, name resolution, attributes, assignments,
callbacks or evaluation of a pasted program.
"""
import ast
import operator
import re

_QUESTION=re.compile(
    r'(?i:что (верн[её]т|выведет|напечатает) python(?: +|: *)(?:для )?(?:выражени[ея] )?[: ]*)'
    r'(.+?)[?!., ]+(?i:ответь (?:только )?числом|(?:дай )?только число)[!.? ]*')
_INTS={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
       ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod}
_ITEMS=(tuple,list,range,set)
_MAX=2048


def integer(n):
    if type(n) is not int or n.bit_length()>256:
        raise ValueError
    return n


def visit(node,depth=0):
    if depth>12:
        raise ValueError
    def child(expr):
        return visit(expr,depth+1)

    if isinstance(node,ast.Constant):
        return integer(node.value)
    if isinstance(node,(ast.Tuple,ast.List,ast.Set)):
        data=[integer(child(x)) for x in node.elts]
        return set(data) if isinstance(node,ast.Set) else data
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.UAdd)):
        n=integer(child(node.operand))
        return -n if isinstance(node.op,ast.USub) else n
    if isinstance(node,ast.BinOp) and type(node.op) in _INTS:
        # Check types before multiplication so repetition can never allocate.
        a=integer(child(node.left))
        b=integer(child(node.right))
        return integer(_INTS[type(node.op)](a,b))
    if isinstance(node,ast.Subscript):
        seq=child(node.value)
        if type(seq) in (list,tuple,range):
            return integer(seq[integer(child(node.slice))])
    if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords:
        name=node.func.id
        if name=='range' and 1<=len(node.args)<=3:
            seq=range(*(integer(child(arg)) for arg in node.args))
            if len(seq)<=_MAX:
                return seq
        if len(node.args)==1:
            value=child(node.args[0])
            if name=='abs':
                return abs(integer(value))
            if type(value) in _ITEMS:
                if name=='len':
                    return len(value)
                if name=='set':
                    return set(value)
                if name=='sorted':
                    return sorted(value)
                # The iteration order of a set is deliberately unspecified.
                if name in ('tuple','list') and type(value) is not set:
                    return list(value)
                if name in ('sum','max','min'):
                    return integer({'sum':sum,'max':max,'min':min}[name](value))
    raise ValueError


def answer(question):
    if len(question)>512 or 'python' not in question.casefold():
        return
    match=_QUESTION.fullmatch(question.strip())
    if not match:
        return
    code=match[2].strip()
    if len(code)>2 and code.startswith('`') and code.endswith('`'):
        code=code[1:-1].strip()
    if not re.fullmatch(r'[a-zA-Z0-9 +*/%(),\[\]{}_-]+',code):
        return
    try:
        tree=ast.parse(code,mode='eval').body
        if sum(1 for _ in ast.walk(tree))>100:
            return
        if (match[1].casefold() in ('выведет','напечатает') and isinstance(tree,ast.Call)
                and isinstance(tree.func,ast.Name) and tree.func.id=='print'
                and len(tree.args)==1 and not tree.keywords):
            tree=tree.args[0]
        return str(integer(visit(tree)))
    except (ValueError,OverflowError,SyntaxError,RecursionError,ZeroDivisionError,IndexError):
        return
