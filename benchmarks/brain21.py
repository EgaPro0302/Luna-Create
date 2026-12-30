"""Generate an offline Obsidian vault. Only Python imports from this source tree."""
from pathlib import Path
import ast, json, math, re, sys

root=Path(__file__).resolve().parents[1]
vault=root/'Luna Brain'
modules={p.stem:p for p in (root/'src/luna').glob('*.py')}
branches=[
 ('Окна','windows','benchmarks/visible24.py','Активация → проверка PID → фокус','KWin хранит пару событий в памяти процесса Luna. Без истории нужно уточнение. Проверка эффекта идёт через новый снимок KWin.','KDE'),
 ('Выпуски','releases','tests/test_follow24.py','Версия → первоисточник → сайт','Два формата страниц. Смена темы снимает выбор. Cancel завершает уточнение адреса. Журнал передачи не доказывает загрузку страницы.','частично'),
 ('Группы','inventory','tests/test_dev24.py','Каталог → две группы → архивы','Семь строк в группе. Сверка области и ревизии. Раскрытие сохраняет даже короткую выборку архивов. Ограничения см. в отчёте dev24.','проверено'),
 ('Ввод','ui','tests/queue251.py','Enter → очередь → Job','Экспорт не забирает Enter. Чат, модель, папка, разрешения, текст и исход действия проверяются перед отложенной отправкой. Ctrl+Shift+F12 включает диагностику, Ctrl+Shift+J открывает задачи.','проверено'),
 ('Отмена','local_stream','tests/test_cancel251.py','Стоп → release → свободный слот','Для генерации используется отдельное соединение. После прерывания проверяются событие освобождения и состояние слота. На Max подтверждена отмена в потоке.','частично'),
 ('Модели','binding','tests/test_binding251.py','Ручной профиль → SHA-256 → процесс','При возврате в пределах сеанса сверяется ревизия файлов. Каждый новый сервер проходит отдельную проверку PID, сокета, параметров и открытых весов.','проверено'),
 ('Программы','catalog','benchmarks/astra_windows.py','Имя → запись → окно','Для запуска нужен контроль. Системная запись проверяется повторно.','KDE'),
 ('Файлы','selection','tests/test_astra.py','Седьмой файл → item7 — отчёт.pdf','Список по имени требует права на имена. Эталон в benchmarks/desktop_p0.py. Геометрия Plasma не установлена.','проверено'),
 ('Пример Go','example','tests/test_dev23.py','Книга 1.txt → запись → чтение','Редактору передаётся только проверенный путь.','частично'),
 ('Документы','pdf_search','tests/test_pdf_search.py','Тема → страницы PDF','Нужны список и чтение. Вложения не передаются в сеть.','проверено'),
 ('Зрение','vision','tests/test_vision_final251.py','Вложение → OCR → зрение → вычисление','Базовое зрение прошло смену цифр и возврат на фото. Для экрана нужны активная сессия и свежие кадры. Источник, поколение и отзыв проверяются повторно. Живой экран не испытан.','частично'),
 ('Интернет','web','benchmarks/research21.py','Python и Go → пять разделов документации','Не передавать приватный текст. Нужен сетевой режим. Проверен поиск на русском через DuckDuckGo Lite. Отбор по словам темы.','частично'),
 ('Firefox','browser','benchmarks/firefox21.py','Разрешённая вкладка → DOM','Локальный сокет и разрешение вкладки. Штатный жест владельца не проверен.','частично'),
 ('Проекты','amend','benchmarks/review21.py','Ревизия → правка → сверка','Правка return требует точного текста, предыдущего обзора и подтверждения.','проверено'),
 ('Измерения','metrics','benchmarks/window251.py','Enter → видимый ответ → сверка','Время первого символа и правильного слова учитываются отдельно. Журналы в docs/release/dev25.1. Пересчёт через benchmarks/report251.py.','частично'),
 ('Приёмка','task_state','benchmarks/replay23.py','План → журнал → восстановление','Не повторять действие с неизвестным результатом. Открытые проверки в NEXT.','частично')]
def save(name,text):
    path=vault/name
    if '--check' in sys.argv:
        assert path.read_text()==text,path
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(text)
def graph(name,nodes,edges):
    ids={node['id'] for node in nodes}
    assert len(ids)==len(nodes)
    assert all(a in ids and b in ids for a,b in edges)
    values=[dict(id='link'+str(i),fromNode=a,toNode=b) for i,(a,b) in enumerate(edges)]
    save(name+'.canvas',json.dumps(dict(nodes=nodes,edges=values),indent=1,ensure_ascii=False)+'\n')
def note(key,title,x,y,color):
    return dict(id=key,type='file',file=title+'.md',x=x,y=y,width=370,height=210,color=color)
next_step=(root/'docs/release/NEXT.md').read_text().splitlines()[0]
assert re.match(r'R\d\d',next_step)
save('Где мы сейчас.md',f'# Luna Astra · dev25.1\n\n{next_step}\n\n[[Luna Core]] · [[Карта.canvas]] · [[Импорты.canvas]]\n\n[Журнал](../docs/release/PROGRESS.md) · [Результаты](../docs/release/DEV25.1.md) · [Продолжение](../docs/release/NEXT.md)\n\nЭто снимок сборки. Фиолетовый центр — координатор, зелёные ветви проверены на указанном стенде, жёлтые частичны, голубые — опыты.\n')
save('Luna Core.md','# Luna Core\n\n[Решение](../src/luna/executive.py) получает текст от [Engine](../src/luna/engine.py). Сохраняет шаг до действия и проверяет результат через адаптер. [[Где мы сейчас]]\n\n'+' · '.join('[['+row[0]+']]' for row in branches)+'\n')
nodes=[note('core','Luna Core',0,0,'6')]
for i,(title,key,test,scenario,desc,status) in enumerate(branches):
    assert (root/test).is_file()
    angle=i*2*math.pi/len(branches)
    nodes.append(note(key,title,round(960*math.cos(angle)),round(610*math.sin(angle)),{'частично':'3','опыт':'5'}.get(status,'4')))
    extra='\n[Фикстура](../benchmarks/desktop_p0.py) · [Результат](../docs/release/PROGRESS.md#r05)\n' if key=='inventory' else ''
    save(title+'.md',f'# {title} · {status}\n\n{scenario}\n\n{desc}\n\n[[Luna Core]] · [Модуль](../src/luna/{key}.py) · [Тест](../{test}) · [Решения](../docs/release/DECISIONS.md)\n'+extra)
graph('Карта',nodes,[('core',n['id']) for n in nodes[1:]])
edges=set()
for k,p in modules.items():
    for n in ast.walk(ast.parse(p.read_text())):
        if isinstance(n,ast.ImportFrom) and n.level==1:
            for dest in [n.module] if n.module else [a.name for a in n.names]:
                if dest in modules and dest!=k:edges.add((k,dest))
graph('Импорты',[dict(id=k,type='text',text=k+'.py',x=i%9*300,y=i//9*170,width=240,height=110)
                  for i,k in enumerate(sorted(modules))],sorted(edges))
template=Path(__file__).with_name('brain.html').read_text()
save('index.html',template.replace('/*branches*/',json.dumps(branches,ensure_ascii=False)).replace('ACTIVE_STEP',next_step[:3]).replace('N_BRANCHES',str(len(branches))))
for p in vault.glob('*.md'):
    for path in re.findall(r'\]\(([^)#]+)',p.read_text()):
        assert (vault/path).is_file(),path
    for name in re.findall(r'\[\[([^\]]+)\]\]',p.read_text()):
        assert (vault/(name if name.endswith('.canvas') else name+'.md')).is_file()
for canvas in ('Карта.canvas','Импорты.canvas'):
    graph_data=json.loads((vault/canvas).read_text())
    ids={node['id'] for node in graph_data['nodes']}
    assert len(ids)==len(graph_data['nodes'])
    for node in graph_data['nodes']:
        if node['type']=='file':
            assert (vault/node['file']).is_file(),node
    for edge in graph_data['edges']:
        assert edge['fromNode'] in ids and edge['toNode'] in ids,edge
print(len(modules),'modules',len(edges),'direct relative imports',len(branches),'branches')
