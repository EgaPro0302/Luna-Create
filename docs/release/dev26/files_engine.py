from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from luna.engine import Engine
from luna.desktop import DesktopAgent
from luna.access import Access
with TemporaryDirectory() as d:
    p=Path(d)/'data'
    p.mkdir()
    e=Engine(Path(d))
    e.access=Access(d)
    e.access.grant(p)
    e.desktop=DesktopAgent(e)
    e.desktop.inventory.root=p
    e.tool_root=str(p)
    e.approve=lambda *a:True
    def ask(t):
        result=[]
        e.answer([],t,[],(1,False),result.append,lambda *_:None,lambda:False)
        print(t,'→',''.join(result).replace(str(p),'[root]'),e.outcome)
    with patch.object(e,'start',side_effect=AssertionError('unexpected model')), patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)):
        try:
            for i in ['A','B']:
                (p/i).mkdir()
                (p/i/'Маяк.txt').write_text('текст')
            ask('Найди файлы Маяк')
            ask('Покажи найденные')
            (p/'Маяк.txt').touch()
            ask('второй')
            ask('нет, из первой папки')
            ask('открой рядом')
            ask('отсортируй файлы по типам')
            ask('отмени изменения')
            with ZipFile(p/'Тест.zip','w') as archive:
                archive.writestr('abc.txt','abc')
            ask('Распакуй Тест.zip')
            ask('Отмени изменения')
            ask('Найди файл пропавший')
            ask('Не помню')
        finally:
            e.close()
