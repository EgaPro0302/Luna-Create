"""One system-Python AT-SPI query, scoped to a single PID and top-level window."""
import json
import re
import sys

def safe(name):
    return bool(re.fullmatch(r'[a-zа-яё][a-zа-яё -]{1,55}',name,re.I)
                and not re.search(r'парол|секрет|токен|ключ|доступ|оплат|покуп|платеж|платёж|публи|удал|защит|соглас|отправ|установ|админ|разреш|данны|синхрон|подели|подпис|парол|вход|сетев|облак|secret|password|token|payment|security|privacy|delete|purchase|send|install|share|sync|login|allow|permission|consent|upload|admin|public|private|passkey|clipboard|буфер',name,re.I))

def nodes(A,req):
    def children(node):
        for i in range(min(node.get_child_count(),256)):
            child=node.get_child_at_index(i)
            if child:
                yield child
    roots=[win for app in children(A.get_desktop(0)) if app.get_process_id()==req['pid']
           for win in children(app) if win.get_name()==req['title']]
    if len(roots)!=1:
        raise ValueError
    todo=roots
    found={}
    for _ in range(1200):
        if not todo:
            break
        item=todo.pop()
        role=item.get_role()
        if role in (A.Role.PASSWORD_TEXT,A.Role.ENTRY,A.Role.TEXT,A.Role.DOCUMENT_WEB,A.Role.DOCUMENT_TEXT):
            continue
        if role==A.Role.CHECK_BOX:
            flags=item.get_state_set()
            name=item.get_name() or ''
            if safe(name) and all(flags.contains(k) for k in (A.StateType.SHOWING,A.StateType.ENABLED)) and not flags.contains(A.StateType.INDETERMINATE):
                found[name]=None if name in found else (flags.contains(A.StateType.CHECKED),item)
        else:
            todo.extend(children(item))
    if todo:
        raise ValueError
    return {k:v for k,v in found.items() if v}

def main():
    import gi
    gi.require_version('Atspi','2.0')
    from gi.repository import Atspi as A
    req=json.loads(sys.stdin.readline())
    current=nodes(A,req)
    if 'set' in req:
        name,desired=req['set']
        before,item=current[name]
        if before!=desired:
            actions=[i for i in range(item.get_n_actions())
                     if (item.get_action_name(i) or '').casefold() in ('toggle','переключить')]
            if len(actions)!=1:
                raise ValueError
            print('ready',flush=True)
            if sys.stdin.readline().strip()!='commit':
                raise InterruptedError
            fresh=nodes(A,req).get(name)
            if not fresh or fresh[0]!=before or fresh[1]!=item:
                raise ValueError
            if not item.do_action(actions[0]):
                raise ValueError
        print('{}')
    else:
        print(json.dumps({key:value for key,(value,item) in current.items()}))

if __name__=='__main__':
    try:
        main()
    except Exception:
        sys.exit(1)
