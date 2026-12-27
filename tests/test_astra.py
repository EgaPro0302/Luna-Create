from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from benchmarks.desktop_p0 import Engine,setup,ask,populate
from luna.executive import interpret
from luna.task_state import Checkpoint


class CoreTest(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p=Path(tmp.name)
        self.e=Engine(p)
        self.addCleanup(self.e.close)
        self.root=p/'desk'
        self.root.mkdir()
        setup(self.e,self.root)
        self.c=self.e.desktop.controller

    def test_identity(self):
        self.assertIn('Luna',ask(self.e,'Привет! Как тебя зовут?')[0])
        self.assertIn('уточнить',ask(self.e,'А какая именно?',2)[0])
        self.assertIn('не загружена',ask(self.e,'А какая именно?',history=[('assistant','Я Luna','Личность')])[0])

    def test_kde(self):
        self.c.windows.show_desktop=Mock(return_value=True)
        self.e.approve.return_value=True
        for q in ['Покажи рабочий стол','Нажми Alt Tab на рабочий стол','Альтабнись на рабочий стол']:
            self.assertIn('показан',ask(self.e,q)[0])
        for q in ['Как это сделать?', 'Не делай этого']:
            ask(self.e,q)
        self.assertEqual(self.c.windows.show_desktop.call_count,6)

    def test_pair(self):
        self.c.launch=Mock(return_value='подтверждено')
        ask(self.e,'Лун, запусти мне фаер фокс и вижуал студио код')
        self.assertEqual([x.args[0] for x in self.c.launch.call_args_list],['firefox','code'])
        self.assertEqual(len(Checkpoint(self.e,1,'astra').data['steps']),2)
        self.e.access.settings().setValue('preset','deny')
        with self.assertRaises(ValueError):
            ask(self.e,'Открой VS Code и Firefox')
        self.assertEqual(self.c.launch.call_count,2)

    def test_inventory(self):
        populate(self.root)
        for q,expected in [('Сколько всего txt?', '4'),('Назови только PDF','item2.PDF\nitem7 — отчёт.pdf\nitem11.PdF'),
                           ('назови второй PDF','item7 — отчёт.pdf'),('Сколько PDF с подпапками?','4'),
                           ('Сколько txt с подпапками?','5'),('Назови седьмой файл по имени на рабочем столе','item7 — отчёт.pdf')]:
            self.assertEqual(ask(self.e,q)[0],expected)

    def test_unknown_does_not_repeat(self):
        self.c.launch=Mock(side_effect=OSError)
        with self.assertRaises(ValueError):
            ask(self.e,'Открой Firefox')
        self.e.access.settings().setValue('control',True)
        self.c.windows.list=Mock(return_value=[dict(app='org.mozilla.firefox')])
        self.assertIn('окно есть',ask(self.e,'Продолжи запуск')[0])
        self.assertIn('Нет запуска',ask(self.e,'Проверь запуск',2)[0])
        self.c.launch.assert_called_once()

    def test_external_catalog(self):
        from luna.catalog import scan
        (self.root/'invented.desktop').write_text('[Desktop Entry]\nType=Application\nName=Кофе и молоко\nExec=never\n')
        items=scan((self.root,),1)
        with patch('luna.catalog.entries',return_value=items),patch('PySide6.QtCore.QProcess.startDetached') as run:
            self.assertEqual(interpret('Открой Кофе и молоко',[]).targets,('desktop:invented',))
            with self.assertRaisesRegex(ValueError,'не проверен'):
                ask(self.e,'Открой Кофе и молоко')
            run.assert_not_called()

    def test_conditional_and_duplicate(self):
        self.c.launch=Mock(return_value='подтверждено')
        with patch('luna.applications.installed',side_effect=[True,False]):
            ask(self.e,'Открой Firefox и VS Code, только если есть обе')
        self.c.launch.assert_not_called()
        ask(self.e,'Открой VS Code и ви эс код')
        self.c.launch.assert_called_once()

    def test_wait_for_topic(self):
        import json
        self.c.launch=Mock(return_value='подтверждено')
        self.e.access.settings().setValue('control',True)
        result,source=ask(self.e,'Лун, запусти мне виэскод и Fire Фокс, потом в браузере найди пять источников по теме и открой второй')
        history=[('assistant',result,source)]
        hits=[dict(title='Порядочность в Доте',url='https://example.'+domain+'/article') for domain in ['org','com','net']]
        with patch('luna.web.download',return_value=json.dumps(dict(hits=hits))),patch(
                'luna.web.read_article',return_value='Independent page'),patch('luna.web.open_url',return_value='Передан') as opened:
            answer,_=ask(self.e,'как поднять порядочность в Доте',history=history)
            self.assertIn('Прочитано 3 из 3',answer)
            self.assertEqual(opened.call_args.args[0],hits[1]['url'])
            self.assertEqual(self.c.launch.call_count,2)

    def test_change_line(self):
        self.e.access.grant(self.root)
        self.e.approve.return_value=True
        raw='Один\nДва\nТри\nЧетыре\nПять\nШесть\nСемь\nВосемь'
        ask(self.e,'Создай файл rhyme.txt и запиши туда «'+raw+'»')
        ask(self.e,'Замени третью строку на «Заря»')
        ask(self.e,'Переименуй его в стих.txt')
        f=self.root/'стих.txt'
        self.assertEqual(f.read_text(),raw.replace('Три','Заря'))
        f.write_text('Другой текст')
        with self.assertRaises(ValueError):
            ask(self.e,'Замени первую строку на «Сбой»')
        self.assertEqual(f.read_text(),'Другой текст')

    def test_review_and_change(self):
        self.e.access.grant(self.root)
        project=self.root/'Luna'
        project.mkdir()
        f=project/'desktop.py'
        original='def route(key):\n    if key=="alt-tab":\n        return "wrong"\n'
        f.write_text(original)
        question='Открой проект Luna, посмотри, почему не работает Alt+Tab, и предложи исправление'
        self.assertIn('desktop.py:3',ask(self.e,question)[0])
        change='В проверенном файле desktop.py замени return «wrong» на «alt-tab»'
        with self.assertRaises(ValueError):
            ask(self.e,change)
        self.assertEqual(f.read_text(),original)
        self.e.approve.return_value=True
        self.assertIn('проверено',ask(self.e,change)[0])
        self.assertEqual(f.read_text(),original.replace('"wrong"',"'alt-tab'"))

    def test_select_go(self):
        for name in ['One','Two']:
            (self.root/name).mkdir()
            (self.root/name/'main.go').write_text('package main\n')
        self.e.access.grant(self.root)
        with patch('luna.review.os.access',return_value=True),patch.object(self.c,'open_code') as opened:
            self.assertIn('Two/main.go',ask(self.e,'Открой VS Code на main.go в проекте Two')[0])
            self.assertEqual(opened.call_args.args[0],self.root/'Two/main.go')
            with self.assertRaises(ValueError):
                ask(self.e,'Открой VS Code на other.go в проекте One')
            opened.assert_called_once()

    def test_existing_process(self):
        target=dict(id='target',app='kcalc',pid=12,active=False)
        before=dict(id='before',app='Luna',pid=20,active=True)
        self.e.access.settings().setValue('control',True)
        wm=self.c.windows
        wm.list=Mock(return_value=[before,target])
        def switch(cmd):
            self.assertEqual(cmd,dict(focus='target',pid=12,before='before'))
            before['active']=False
            target['active']=True
        wm._query=Mock(side_effect=switch)
        with patch('luna.applications.installed',side_effect=AssertionError),patch('PySide6.QtCore.QProcess.startDetached',side_effect=AssertionError):
            self.assertIn('Активно',ask(self.e,'Запусти калькулятор')[0])
