"""Offline project review over synthetic data without starting an editor."""
import tempfile
from pathlib import Path
from luna.engine import Engine
from luna.storage import database
from luna.access import Access
from luna.config import MODEL
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    database(root).close()
    project=root/'Luna'
    project.mkdir()
    (project/'router.py').write_text('def route(command):\n    if command=="start":\n        return 7234\n    return -1\n')
    e=Engine(root,model=MODEL)
    e.tool_root=str(root)
    e.access=Access(root)
    e.access.grant(root,['list','read'])
    try:
        out=[]
        source=e.answer([],'Найди проект Luna, открой файл router.py и объясни, какое число вернет route("start")',[],(1,False),out.append,lambda *_:None,lambda:False)
        print(source,''.join(out))
        assert '7234' in ''.join(out) and 'router.py' in source
    finally:
        e.close()
