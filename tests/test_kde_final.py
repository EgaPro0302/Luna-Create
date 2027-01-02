"""Desktop integration with deterministic, explicitly simulated OS boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from benchmarks.desktop_p0 import Engine,ask,setup
from luna import system26
from luna.demonstrate26 import observe
from luna.intent26 import normalize


class Desktop(TestCase):
    def setUp(self):
        path=Path(self.enterContext(TemporaryDirectory()))
        self.e=e=Engine(path)
        self.addCleanup(e.close)
        setup(e,path)
        e.access.settings().setValue('control',True)
        self.ctl=e.desktop.controller
        self.ctl.stop.wait=Mock()
        self.w=e.desktop.windows
        self.luna=dict(app='Luna',resource='Luna',pid=11,id='A',title='Chat',active=True,minimized=False)
        self.browser=dict(self.luna,id='B',pid=21,app='org.mozilla.firefox',resource='firefox',
                          title='Пример',active=False)
        self.items=[self.luna,self.browser]
        self.w._query=Mock(side_effect=self.query)
        self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))
        self.enterContext(patch('luna.applications.installed',return_value=True))

    def query(self,payload=None):
        if payload and 'focus' in payload:
            for w in self.items:
                if w['id']==payload['focus']:
                    w['minimized']=payload.get('action')=='minimize'
                    w['active']=not w['minimized']
                    if payload.get('action')=='maximize':
                        w['maximized']=True
                else:
                    w['active']=False
        return self.items

    def send(self,q,chat=1):
        return ask(self.e,q,chat)[0]

    def test_chat_scope_and_return(self):
        self.send('Открой браузер')
        self.browser['active']=False
        self.luna['active']=True
        self.assertIn('Какое окно',self.send('Сверни его',2))
        self.assertFalse(self.browser['minimized'])
        self.send('Сверни его')
        self.assertTrue(self.browser['minimized'])
        self.send('Разверни обратно')
        self.assertTrue(self.browser['active'])
        self.assertFalse(self.browser['minimized'])
        self.assertFalse(self.browser.get('maximized'))
        self.send('Разверни его на весь экран')
        self.assertTrue(self.browser['maximized'])
        self.e.start.assert_not_called()

    def test_stale_id_and_impostor(self):
        self.send('Открой Firefox')
        self.browser['pid']+=1
        self.items.append(dict(self.browser,id='F',app='Kate',resource='kate',title='Firefox'))
        self.send('Сверни его')
        self.assertEqual(self.e.outcome,'not_found')
        self.assertFalse(any(w['minimized'] for w in self.items))

    def test_profile_not_ready(self):
        self.browser['title']='Firefox — Choose User Profile'
        from luna.applications import ProfileRequired
        with self.assertRaisesRegex(ProfileRequired,'выбор профиля'):
            self.ctl.launch('firefox',lambda:False)

    def test_unique_roles_and_partial(self):
        def launch(key,cancelled):
            if key=='konsole':
                raise ValueError('Приложение не установлено.')
            return 'Подтверждено · '+key
        self.ctl.launch=Mock(side_effect=launch)
        result=self.send('Запусти терминал и калькулятор и терминал')
        self.assertEqual(self.e.outcome,'partial')
        self.assertIn('не установлено',result)
        self.assertIn('kcalc',result)
        self.assertEqual([x.args[0] for x in self.ctl.launch.call_args_list],['konsole','kcalc'])
        with patch('luna.applications.directory_handler',return_value='dolphin'):
            for q in ('Открой проводник','Запусти файловый менеджер','Открой программу, в которой я смотрю файлы'):
                self.assertIn('dolphin',self.send(q))
        self.e.start.assert_not_called()

    def test_no_launch_from_alternatives_or_veto(self):
        self.ctl.launch=Mock()
        for q in ('Не открывай калькулятор и терминал','Открой калькулятор или терминал',
                  'Открой браузер и не открывай терминал'):
            self.send(q)
        self.ctl.launch.assert_not_called()
        for q in ('открой файл «терминал и калькулятор»','запусти терминал /bin/false',
                  'открой терминал и папку «музыка»'):
            self.assertIsNone(system26.application_request(self.e,q,{},lambda:False,Mock()))
        self.ctl.launch.assert_not_called()

    def test_titles_are_filtered(self):
        self.e.access.set_rule('browser','deny','firefox')
        result=self.send('Покажи открытые программы')
        self.assertNotIn('Пример',result)
        self.assertNotIn('org.mozilla',result)
        self.assertIn('Chat',result)

    def test_wrong_device_fails_before_set(self):
        self.e.approve.return_value=True
        with patch('luna.system26.sink',side_effect=[('1','10'),('1','10'),('1','11')]), \
                patch('luna.system26.run',return_value=b'Volume: 0.41') as run:
            with self.assertRaisesRegex(ValueError,'изменилось'):
                self.send('Сделай громкость 35 %')
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0][1],'get-volume')

    def test_absolute_relative_and_context(self):
        self.e.approve.return_value=True
        value=[44]
        def run(args):
            if args[1]=='set-volume':
                self.assertEqual(args[2],'21')
                value[0]=int(args[3].rstrip('%'))
            else:
                return f'Volume: {value[0]/100:.2f} [MUTED]'.encode()
        with patch('luna.system26.sink',return_value=('21','40')),patch('luna.system26.run',side_effect=run):
            self.send('Сделай громкость 35 процентов')
            self.assertEqual(value[0],35)
            self.send('Уменьши ещё на 10 процентных пунктов',2)
            self.assertEqual(value[0],35)
            self.send('Уменьши ещё на 10 процентных пунктов')
            self.assertEqual(value[0],25)
            self.send('Установи системную громкость 115%')
            self.assertEqual(value[0],25)
            self.assertEqual(self.e.approve.call_count,2)

    def test_native_operation_aborts_if_pointer_moves(self):
        target=dict(self.luna,app='TestForm')
        self.w._query.side_effect=[ [dict(target,cursor=[10,20])],[dict(target,cursor=[11,20])] ]
        child=Mock()
        child.stdout.readline.return_value=b'ready\n'
        with patch('luna.demonstrate26.subprocess.Popen') as create,patch(
                'luna.demonstrate26.select.select',return_value=([child.stdout],[],[])):
            create.return_value.__enter__.return_value=child
            with self.assertRaises(InterruptedError):
                observe(self.e,target,lambda:False,('Образец','Два  слова'),fields=True,guard=Mock())
        self.assertEqual(child.stdin.write.call_count,1)

    def test_do_not_invert_off(self):
        for text in ('выключи музыку','Выключи настройку «Полоса» в TestForm'):
            self.assertEqual(normalize(text),text)

    def test_no_secret_or_submit(self):
        for text in ('нажми кнопку «Отправить» в окне TestForm',
                     'введи «текст» в поле «Пароль» в окне TestForm'):
            self.send(text)
            self.assertEqual(self.e.outcome,'forbidden')
        self.e.approve.assert_not_called()
        self.w._query.assert_not_called()
