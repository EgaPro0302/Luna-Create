"""Synthetic Engine replay. Deny model, network, screen and external effects."""
import json
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch, Mock
from time import perf_counter
from benchmarks.desktop_p0 import Engine, setup, ask

OWNER = [
'Почему зимой изо рта идёт пар?',
'Объясни это так, будто мне семь лет',
'Мне бы сейчас редактор кода открыть, ну тот, который Visual Studio Code',
'Открой браузер и зайди там на GitLab',
'Переключись, пожалуйста, на приложение, которое было открыто перед тобой',
'Расскажи, что у меня лежит на рабочем столе, отдельно папки, отдельно файлы',
'А сколько среди них архивов?',
'Узнай, какая сейчас последняя стабильная версия Blender и что в ней изменилось',
'Открой официальный сайт этой программы',
'Создай на рабочем столе новый текстовый файл «Проверка Луны 23» и напиши туда пять интересных фактов о руководстве']
# Fixed before tuning. Expected effects / status in restricted profile.
CONTROL=[
('Мне бы редактор открыть, ну тот, который Kate','kate'),
('Открой Kate','kate'),
('Запусти Firefox, ой, лучше Chromium, Firefox не открывай','chromium'),
('Как запустить Dolphin?', 'Справка'),
('Запусти Kate и Firefox, только если есть обе','unavailable'),
('Запусти браузер и там открой сайт https://example.org','unavailable'),
('Вернись в предыдущее приложение','waiting'),
('Покажи отдельно файлы и папки на рабочем столе','pack10'),
('Узнай последнюю стабильную версию Krita','unavailable'),
('Открой «Неизвестный редактор»','waiting'),
('Создай на рабочем столе текстовый файл «Новый список» и напиши туда три факта о деревьях','model'),
('Запусти Kate, нет, не запускай Kate','waiting')]
def replay(indices,questions):
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        desk=root/'Desktop'
        desk.mkdir()
        (desk/'Folder.zip').mkdir()
        for i in range(11):
            (desk/f'pack{i}.{("ZIP","tar.gz")[i%2]}').touch()
        (desk/'link.desktop').touch()
        e=Engine(root)
        setup(e,desk)
        e.access.grant(desk)
        history=[]
        effects=[]
        e.desktop.controller.launch=Mock(side_effect=lambda target,*a: effects.append(target) or 'adapter')
        e.desktop.windows.list=Mock(return_value=[])
        e.access.settings().setValue('control',True)
        e.access.settings().setValue('internet','off')
        try:
            for i in indices:
                effects.clear()
                start=perf_counter()
                try:
                    result,src=ask(e,questions[i],history=history)
                except (AttributeError,AssertionError,ValueError,OSError) as exc:
                    result,src=str(exc),type(exc).__name__
                history.extend([('user',questions[i],''),('assistant',result,src)])
                print(json.dumps(dict(group=indices,id=i+1,source=src,result=result[:400],effects=effects,
                    status=e.outcome,elapsed=round(perf_counter()-start,5)),ensure_ascii=False),flush=True)
        finally:
            e.close()

if __name__=='__main__':
    with patch('luna.applications.installed',side_effect=lambda n:n!='firefox'),patch('luna.catalog.entries',return_value={}),patch('luna.vision.screen_answer',side_effect=AssertionError('screen')),patch('luna.web.download',side_effect=AssertionError('network')),patch('PySide6.QtCore.QProcess.startDetached',side_effect=AssertionError('external')):
        for group in [list(range(10)),[0,1],[5,6],[7,8]]+[[i] for i in (0,2,3,4,5,7,9)]:
            replay(group,OWNER)
        for i in range(len(CONTROL)):
            replay([i],[q for q,_ in CONTROL])
