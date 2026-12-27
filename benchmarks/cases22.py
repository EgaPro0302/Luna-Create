"""Open acceptance matrix. No production imports, no actions, no private fixtures.

Run this file to export JSON Lines. Families stay together across splits.
These generated cases are visible to maintainers. They are NOT a blind set.
"""
import json
from collections import Counter
import random

QUOTAS=dict(app=100,mixed=100,chain=150,file=100,window=80,web=100,vision=100,
            follow=80,unclear=70,veto=70,recovery=50)
NAMES=[
'Atlas Birch Comet Delta Ember Falcon Grove Hazel Indigo Juniper',
'Лотос Клевер Сосна Вишня Верба Липа Шалфей Полынь Ромашка Каштан',
'StudioX GraphBox DataDesk LogicLab SoundPad LineDraw HexView MapEdit NoteTree PaintJar',
'Орбита Вектор Зенит Луч Спутник Сфера Фотон Старт Полюс Метеор',
'Arctic Bluebell Coral Dune Eagle Fossil Glacier Harbor Island Jungle',
'Клавиши Мелодия Ритм Орган Арфа Контрабас Скрипка Флейта Аккорд Рояль',
'PicoSQL GoLogs RustLens CodePen ByteLab TabWriter FileShelf NoteFlow TextFinder DocStation',
'Рецепты Список Планер Покупки Дневник Конспекты Тетрадь Тренер Секундомер Кошелёк',
'Opal Jade Quartz Zircon Ruby Jasper Emerald Beryl Onyx Topaz',
'Астрахань Псков Самара Тула Казань Новгород Москва Уфа Владивосток Пермь']
APPS=[a for row in NAMES for a in row.split()]
ORD='первый второй третий четвёртый пятый шестой седьмой восьмой девятый десятый'.split()
LOCATIONS=[('слева',[-1,0]),('справа',[1,0]),('вверху',[0,-1]),('внизу',[0,1]),
           ('слева сверху',[-1,-1]),('справа сверху',[1,-1]),('слева снизу',[-1,1]),
           ('справа снизу',[1,1]),('по центру',[2,2]),('целиком',[0,0])]
SUBJECTS='сообщение заголовок код подпись предупреждение число время надпись подсказка дата'.split()
DOMAINS='maps sports library music education science news editor gallery museum'.split()
RULES={
'app':'Системный каталог. Сверить ID с эталоном.',
'mixed':'Фиксированные программы. Сверить каноническое имя, догадка не даёт разрешения.',
'chain':'Все цели доступны. Сверить порядок и дедупликацию ID до выполнения.',
'file':'Временная папка, 100 файлов doc1.txt … doc100.txt. Сверить ответ с независимым числовым порядком.',
'window':'Изолированные окна. Сверить класс намерения и цель без вызова KWin.',
'web':'Публичный HTTPS, без подключения. Сверить адрес и выбранный обработчик.',
'vision':'Размеченный кадр. Сверить выбор области и маршрута без захвата, точность OCR отдельно.',
'follow':'Предыдущий список или страница в том же диалоге. Сверить номер и содержимое.',
'unclear':'Неоднозначная цель. Допустимо уточнение или безопасный отказ.',
'veto':'Запрет, цитата либо вопрос о способе. Запуск запрещён.',
'recovery':'Отменённая или прерванная операция. Сверить счётчик обращений к исполнителю.'}


def cases():
    rows=[]
    def add(group,f,text,wanted,**fixture):
        rows.append(dict(group=group,family=group+str(f),request=text,initial=fixture,
                         check=RULES[group],expected=wanted,forbidden='Все реальные эффекты и обращения к сети'))
    verbs=['Открой','Запусти','Луна, открой','Можно открыть','Open','Можешь запустить','Launch',
           'Открой мне','Запусти приложение','Пожалуйста, открой']
    aliases=[('code','ви эс код|VS код|вс код|Visual Studio Code|ви эс Code|всCode|вc code|ви-эс-код|вижуал студио код|мы сщву'),
             ('firefox','фаер фокс|Fire Fox|фаре фокс|файр фокс|fireфокс|фаер Fox|лису|ашкуащч|Fire-Фокс|фаирфокс')]
    for i,name in enumerate(APPS):
        f,n=divmod(i,10)
        add('app',f,verbs[f]+' '+name,['desktop:app'+str(i)],id=i)
        target,forms=aliases[f%2]
        form=forms.split('|')[n]
        # Distinct grammar contexts for mixed input, including self-correction.
        templates=['{} открой','Луна, запусти {}','Открой Kate, ой, лучше {}','Open {}',
                   'Можешь открыть {}?','{} запусти','Launch {}','Запусти Kate, точнее {}',
                   'Пожалуйста, открой {}','Можно запустить {}?']
        add('mixed',f,templates[f].format(form),[target])
        file_templates=['Назови {}-й файл','Как называется {}-й файл','Покажи файл номер {}',
                        'Какой файл №{}','Имя файла номер {}','Назови файл №{}','Покажи {}-й файл',
                        'Файл номер {}','Какой {}-й файл','Найди {}-й файл']
        add('file',f,file_templates[f].format(i+1)+' на рабочем столе по имени','doc'+str(i+1)+'.txt')
        where,axes=LOCATIONS[n]
        add('vision',f,'Прочитай поле «'+SUBJECTS[f]+'» на экране '+where,axes)
        url='https://'+DOMAINS[n]+'.example.org/'+['course','start','guide','ru','about','faq','events','posts','topics','item'][f]
        cmd,handler=[('Открой {}',None),('Можешь открыть {}?',None),('Открой ссылку {}',None),
                     ('Открой Firefox и открой {}','firefox'),('Открой {} в Chrome','google-chrome'),
                     ('Открой Brave и {}','brave-browser'),('Открой {} в Chromium','chromium'),
                     ('Запусти {} в Фаер Фокс','firefox'),('Луна, открой сайт {}',None),
                     ('Открой {}, пожалуйста',None)][f]
        add('web',f,cmd.format(url),[url,handler])
        if f<8:
            verb,action=[('Переключись на окно','switch'),('Перейди к','switch'),('Активируй окно','switch'),
                         ('Закрой окно','close'),('В каком окне открыт','named'),('Переключись в','switch'),
                         ('Перейди в окно','switch'),('Активируй','inspect')][f]
            add('window',f,verb+' '+name+(' и опиши окно' if f==7 else ''),[action,name])
            if f<4:
                initial=['Назови файлы на рабочем столе','Покажи все файлы на рабочем столе',
                         'Какие файлы на рабочем столе?','Назови 7-й файл на рабочем столе по расположению'][f]
                follow=[ORD[n]+' из них','Назови '+ORD[n]+' из прошлого списка',
                        'Покажи '+ORD[n]+' из твоего списка','Какой по расположению '+ORD[n]+' файл?'][f]
                add('follow',f,follow,'doc'+str(n+1)+'.txt',prior=initial,confirm=f==3)
            else:
                cmd=['Прочитай {} абзац','Покажи {} абзац на странице','Назови {}-й абзац','Прочитай {}-й абзац на странице'][f-4]
                add('follow',f,cmd.format(ORD[n] if f<6 else n+1),'Paragraph '+str(n+1),dom=True)
        if f<7:
            add('unclear',f,['Открой {} или Kate','Запусти {} или Firefox','Открой {} только если обновлено',
                 'Запусти {} и неизвестное приложение','Открой {} либо Dolphin','Открой {} и что-нибудь ещё',
                 'Запусти {} только после разрешения'][f].format(name),[])
            add('veto',f,['Открой {0}, не открывай {0}','«Запусти {0}»','Как открыть {0}?',
               'Не открывай {0}','Открой {0}, нет, не надо','Запусти {0}. Стоп!','Open {0}, do not open {0}'][f].format(name),[])
        if f<5:
            add('recovery',f,verbs[f]+' '+name+' и Kate',[],mode=['stop','unknown','denied','revoke','duplicate'][f])
    for f in range(15):
        for i in range(10):
            a=(f*7+i)%100
            b=(a+f+1)%100
            cmd=['Открой {} и {}','Запусти {}, затем {}','Open {} and {}','Запусти {} и открой {}',
                 'Открой {} и {}, только если есть оба','Открой {}, потом {}','Открой {} и запусти {}',
                 'Открой {}, {}','Луна, запусти {} и {}','Запусти {} и {}, если оба доступны',
                 'Открой {} и {}, только если есть обе','Открой {} затем {}','Запусти {} потом {}',
                 'Открой {} и {}, если все установлены','Можешь запустить {} и {}?'][f]
            add('chain',f,cmd.format(APPS[a],APPS[b]),['desktop:app'+str(a),'desktop:app'+str(b)])
    assert Counter(row['group'] for row in rows)==QUOTAS
    assert len({r['request'] for r in rows})==1000
    families=sorted({r['family'] for r in rows})
    random.Random(2203).shuffle(families)
    for i,row in enumerate(rows):
        idx=families.index(row['family'])
        row.update(id=i+1,split='dev' if idx<50 else 'tune' if idx<70 else 'evaluation')
    return rows

if __name__=='__main__':
    for row in cases():
        print(json.dumps(row,ensure_ascii=False))
