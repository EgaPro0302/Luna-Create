"""Generated variations, not an independent natural language holdout."""
from luna.executive import interpret
names = {
    'code': ['VS Code','вскод','вс код','виэскод','Ви Эс Code','VS код','всCode','Visual Studio Code','визуал студио код','VЅ Cоde','мы сщву'],
    'firefox': ['Firefox','Fire Fox','фаер фокс','файрфокс','FireФокс','Фаер-Fox','фаерфокc','фаер fox','ашкуащч'],
    'kate':['Kate','Кейт'],'dolphin':['Dolphin','Долфин'],'kcalc':['калькулятор','KCalc']}
cases = {}
for ident,aliases in names.items():
    for alias in aliases:
        for form in ('Луна, можешь открыть мне {}?', 'Запусти {}','{} открой пожалуйста','open {}'):
            cases[form.format(alias)]=(ident,)
        for form in ('Не запускай {}','как установить {}?', 'я написал “открой {}”, но ты ничего не делай'):
            cases[form.format(alias)]=()
cases.update({'запусти VS Code и Firefox':('code','firefox'),'открой Firefox и не запускай Discord':('firefox',),
              'открой VS Code и ви эс код':('code',),'открой неизвестное':(),'открой код':(),
              'файл называется Firefox.txt':(),'что лучше — Firefox или Chrome?':()})
for positive in (True,False):
    rows = [(q,t) for q,t in cases.items() if bool(t)==positive]
    errors=[]
    for q,t in rows:
        p=interpret(q,[])
        actual=p.targets if p and p.kind=='launch' else ()
        if actual!=t:
            errors.append(q)
    print('positive' if positive else 'negative',len(rows)-len(errors),len(rows),errors)
