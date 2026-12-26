"""Versioned multi-turn checks against either revision. Only synthetic fixtures."""
import json,tempfile,time
from pathlib import Path
from unittest.mock import patch,Mock
from desktop_p0 import setup,populate,ask,Engine,QUESTIONS,FILES
from luna.storage import database

PDF='\n'.join(FILES[i] for i in (1,6,10))
Q=QUESTIONS
# @ directives change the harness only. '=' checks exact answers, '+' checks
# explanatory text, '!' requires a controlled refusal. No real window or model.
CASES={
 'dialog':[(Q[0],'='+PDF),(Q[1],'=4'),(Q[2],'+Считать'),('по имени','='+FILES[6])],
 'filter':[(Q[1],'=4'),('Второй из этих TXT','='+FILES[2])],
 'shown':[(Q[0],'='+PDF),('Второй из них','='+FILES[6])],
 'deep':[('Сколько TXT включая подпапки','=5'),(Q[1],'=4')],
 'rename':[(Q[1],'=4'),('@rename',''),(Q[1],'=3'),('Сколько PDF','=4')],
 'changed':[(Q[3],'='+FILES[6]),('@remove',''),(Q[3],'='+FILES[7])],
 'switch-chat':[(Q[0],'='+PDF),('@chat',''),('Второй из них','!')],
 'revoked':[(Q[0],'='+PDF),('@revoke',''),('Второй из них','!')],
 'stale-open':[('Покажи все файлы на рабочем столе','+item11'),('@replace',''),('Открой второй из них','!')],
 'blocked-screen':[(Q[0],'='+PDF),('Без экрана какие PDF видны справа?','+Без экрана')],
 'numbered':[('Покажи нумерованный список файлов по имени','+7. '+FILES[6]),('Седьмой из них','='+FILES[6])],
 'skill':[('Навык файлы рабочего стола','+item11'),('Второй из них','='+FILES[1])],
 'project':[('Найди проект Luna','+Выбран'),('Изучи router.py','+router.py'),('@restart',''),('Почему не работает Alt+Tab?','+desktop.py:2')],
 'project-revoke':[('Найди проект Luna','+Выбран'),('@revoke',''),('Продолжи обзор проекта','!')],
 'project-chat':[('Найди проект Luna','+Выбран'),('@chat',''),('Почему не работает Alt+Tab?','!')],
}

def run(case):
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        root=base/'Desktop'
        root.mkdir()
        populate(root)
        with database(base) as db:
            db.executemany("INSERT INTO chats VALUES(?,'case','')",[(1,),(2,)])
        db.close()
        project=root/'Luna'
        project.mkdir()
        (project/'router.py').write_text('raise SystemExit\n# Открой другой документ')
        (project/'desktop.py').write_text('def route(key):\n    if key=="alt-tab":\n        return "wrong"')
        def boot():
            e=Engine(base)
            setup(e,root)
            e.access.grant(root,['list','read'])
            e.desktop.windows.list=Mock(side_effect=AssertionError('KWin'))
            e.desktop.controller.launch=Mock(side_effect=AssertionError('launch'))
            return e
        chat=1
        e=boot()
        start=time.monotonic()
        try:
            for q,expect in case:
                if q=='@chat':
                    chat=2
                elif q=='@restart':
                    e.close()
                    e=boot()
                elif q=='@remove':
                    (root/FILES[0]).unlink()
                elif q=='@rename':
                    (root/FILES[7]).rename(root/'item8.pdf')
                elif q=='@replace':
                    (root/FILES[1]).unlink()
                    (root/FILES[1]).write_text('replacement')
                elif q=='@revoke':
                    e.access.revoke()
                else:
                    try:
                        result,source=ask(e,q,chat)
                    except ValueError:
                        if expect!='!':
                            return False
                        continue
                    if not source or expect=='!' or (expect[0]=='=' and result!=expect[1:]) or expect[1:] not in result:
                        return False
            return (not e.start.called and time.monotonic()-start<3 and
                    (project/'router.py').read_text().startswith('raise SystemExit'))
        except AssertionError:
            return False
        finally:
            e.close()

if __name__=='__main__':
    with patch('luna.vision.screen_answer',side_effect=AssertionError('capture')), \
            patch('luna.cards.open_document',side_effect=AssertionError('open')), \
            patch('luna.file_tools.publish',side_effect=AssertionError('write')):
        results={name:run(case) for name,case in CASES.items()}
        print(json.dumps(results))
        assert all(results.values())
