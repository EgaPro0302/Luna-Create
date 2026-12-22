"""Real model and an isolated grant, never grant access to existing documents."""
from pathlib import Path
from tempfile import TemporaryDirectory
from luna.access import Access
from luna.engine import Engine
from luna.storage import database
from luna.tools import plan

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    database(root).close()
    files = root/'files'
    files.mkdir()
    engine = Engine(root)
    engine.tool_root = str(files)
    engine.access = Access(root)
    engine.access.grant(files)
    engine.approve = lambda *_:False

    def ask(text):
        output = []
        engine.answer([],text,[],(1,False),output.append,lambda _:None,lambda:False)
        print(text,flush=True)
        return ''.join(output)

    try:
        ask('Создай на рабочем столе файл notes.txt и запиши туда Превет, мир!')
        path = files/'notes.txt'
        assert path.read_text()=='Превет, мир!'
        ask('Найди на рабочем столе файл notes.txt, прочитай его, исправь ошибки и сохрани результат')
        assert path.read_text()=='Привет, мир!'
        assert 'Привет, мир!' in ask('Прочитай notes.txt')
        ask('Добавь в конец notes.txt строку Ура')
        assert path.read_text().endswith('Ура')
        assert 'notes.txt' in ask('Найди файлы со словом мир')
        assert 'notes.txt' in ask('Посмотри, какие файлы лежат на рабочем столе')
        ask('Переименуй notes.txt в test.txt')
        assert (files/'test.txt').exists() and not path.exists()
        with engine.client() as client:
            for q in ['Что сейчас открыто на экране?','Что я сейчас делаю?','Посмотри на окно VS Code',
                      'Что написано в этом сообщении?','Какие файлы я сейчас открыл?']:
                assert plan(client,engine.model,q)['tool']=='get_desktop_screenshot',q
        poem = ask('Напиши стих из восьми четверостиший о зиме')
        assert [len(s.splitlines()) for s in poem.split('\n\n')]==[4]*8
        assert len(ask('Напиши 5 пунктов о кофе').splitlines())==5
    finally:
        engine.close()
