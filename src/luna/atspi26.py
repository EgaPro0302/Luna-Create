"""One system-Python AT-SPI query, scoped to a single PID and top-level window."""
import json
import re
import sys

NAVIGATION={'настройки','параметры','справка','settings','preferences','help'}


def safe(name):
    return bool(re.fullmatch(r'[a-zа-яё][a-zа-яё -]{1,55}',name,re.I)
                and not re.search(r'парол|секрет|токен|ключ|доступ|оплат|покуп|платеж|платёж|публи|удал|защит|соглас|отправ|установ|админ|разреш|данны|синхрон|подели|подпис|парол|вход|сетев|облак|secret|password|token|payment|security|privacy|delete|purchase|send|install|share|sync|login|allow|permission|consent|upload|admin|public|private|passkey|clipboard|буфер',name,re.I))

def safe_field(name):
    return safe(name) and not re.search(
        r'код|телефон|адрес|почт|личн|паспорт|войти|логин|сообщени|плат|счет|карт|ключ|банк|'
        r'поиск|команд|search|user|pin|otp|credential|credit|phone|pass|mail|address|auth|'
        r'bank|command|recipient|message|login|account|card|code|terminal',name,re.I)


def nodes(A,req):
    def children(node):
        count=node.get_child_count()
        if not 0<=count<=256:
            raise ValueError
        for i in range(count):
            child=node.get_child_at_index(i)
            if child:
                yield child
    roots=[win for app in children(A.get_desktop(0)) if app.get_process_id()==req['pid']
           for win in children(app) if win.get_name()==req['title']]
    if (len(roots)!=1 or req.get('active') and not roots[0].get_state_set().contains(A.StateType.ACTIVE)):
        raise ValueError
    todo=roots
    found={}
    for _ in range(1200):
        if not todo:
            break
        item=todo.pop()
        role=item.get_role()
        if role in (A.Role.PASSWORD_TEXT,A.Role.DOCUMENT_WEB,A.Role.DOCUMENT_TEXT,
                    A.Role.TERMINAL,A.Role.EMBEDDED):
            continue
        if role in (A.Role.ENTRY,A.Role.TEXT):
            if req.get('fields'):
                flags=item.get_state_set()
                name=item.get_name() or ''
                if (safe_field(name) and item.is_editable_text() and item.is_text() and
                        all(flags.contains(k) for k in (A.StateType.EDITABLE,A.StateType.SHOWING,
                                                          A.StateType.ENABLED)) and not flags.contains(A.StateType.MULTI_LINE)):
                    found[name]=None if name in found else (item.get_character_count()==0,item)
            continue
        if req.get('buttons') and role==A.Role.PUSH_BUTTON:
            flags=item.get_state_set()
            name=item.get_name() or ''
            if safe(name) and all(flags.contains(k) for k in (A.StateType.SHOWING,A.StateType.ENABLED)):
                found[name]=None if name in found else (True,item)
            continue
        if req.get('fields') or req.get('buttons'):
            todo.extend(children(item))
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
    if 'insert' in req and req.get('fields'):
        name,value=req['insert']
        empty,item=current[name]
        if not empty or not safe_field(name) or not re.fullmatch(r'[^\x00-\x1f]{1,256}',value):
            raise ValueError
        print('ready',flush=True)
        if sys.stdin.readline().strip()!='commit':
            raise InterruptedError
        # The object, owner, editable role and empty state must still match.
        fresh=nodes(A,req).get(name)
        if not fresh or not fresh[0] or fresh[1]!=item:
            raise ValueError
        if item.get_character_count()!=0 or not item.set_text_contents(value):
            raise ValueError
        after=nodes(A,req).get(name)
        verified=bool(after and after[1]==item and item.get_character_count()==len(value)
                      and A.Text.get_text(item,0,len(value))==value)
        print(json.dumps({'verified':verified}))
    elif 'press' in req and req.get('buttons'):
        name=req['press']
        if name.casefold() not in NAVIGATION:
            raise ValueError
        _,item=current[name]
        actions=[i for i in range(item.get_n_actions())
                 if (item.get_action_name(i) or '').casefold() in ('press','click','нажать')]
        if len(actions)!=1:
            raise ValueError
        print('ready',flush=True)
        if sys.stdin.readline().strip()!='commit':
            raise InterruptedError
        if nodes(A,req).get(name)!=(True,item) or not item.do_action(actions[0]):
            raise ValueError
        print('{}')
    elif 'set' in req:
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
