from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import Mock, call, patch

from benchmarks.desktop_p0 import Engine, ask, populate, setup
from luna.desktop import route
from luna.windows import SwitchNotSent


def window(app, stack, active=False):
    return dict(app=app,resource=app,id=str(stack),pid=stack,active=active,stack=stack,
                title='Test '+str(stack),minimized=False,eligible=True,output='A',fullscreen=False)


class DesktopCommands(TestCase):
    @patch('luna.applications.installed',return_value=True)
    def test_only_confirmed_targets(self,installed):
        from luna.applications import application_command
        text = 'Луна, можешь открыть Ви Эс Код?'
        self.assertEqual(application_command(text).original,text)
        self.assertEqual(route(text),('launch','code'))
        for action in ['открой фаерфок','запусти kalkulator','открой калькулятр']:
            command = route(action)
            self.assertTrue(command is None or command[0]=='clarify')
        with patch('luna.applications.os.access',return_value=True):
            self.assertEqual(route('Открой браузер')[0],'clarify')
        self.assertIsNone(route('запусти программу /usr/bin/test'))
        self.windows._query.assert_not_called()

    @patch('luna.applications.installed',return_value=False)
    def test_not_installed(self,installed):
        self.windows.list.return_value = [self.luna]
        with self.assertRaisesRegex(ValueError,'не установлено'):
            ask(self.e,'Запусти приложение Firefox')
        self.e.approve.assert_not_called()

    def test_return_scope(self):
        self.e.access.settings().setValue('control',True)
        def focus(data):
            for w in self.windows.list.return_value:
                w['active'] = w['id']==(data['focus'] if isinstance(data,dict) else data)
        self.windows._query.side_effect = focus
        ask(self.e,'альтабнись')
        with self.assertRaisesRegex(ValueError,'предыдущего'):
            ask(self.e,'перейди обратно',chat=2)
        self.luna['pid'] += 10
        with self.assertRaisesRegex(ValueError,'предыдущего'):
            ask(self.e,'перейди обратно')
        self.assertEqual(self.windows._query.call_count,1)

    def test_title_changed_while_reading(self):
        self.luna['active'] = False
        self.firefox['active'] = True
        self.agent.controller.activate = Mock()
        def change(*args,**kwargs):
            self.assertFalse(kwargs['streaming'])
            self.firefox['title'] = 'Другая вкладка'
            return 'СТАРЫЙ ТЕКСТ'
        self.agent.vision.analyze.side_effect = change
        answer = ask(self.e,'Что написано в Firefox?')[0]
        self.assertIn('изменились',answer)
        self.assertNotIn('СТАРЫЙ ТЕКСТ',answer)

    def test_speech(self):
        for phrase in ('Лун, запусти мне, пожалуйста, фаер фокс','Лун, можно мне лису открыть?',
                       'Открой приложение Файрфокс, пожалуйста','Можешь открыть Firefox?',
                       'запусти браузер с лисой','Луна, открой браузер Firefox'):
            self.assertEqual(route(phrase),('launch','firefox'),phrase)
        for phrase in ('альтабнись','альт табнись','альт тб','перейди в другое окно'):
            self.assertEqual(route(phrase),('remote','alt-tab'))
        self.assertEqual(route('перейди обратно'),('back',''))
        for phrase in ('не открывай Firefox','что значит альтабнуться?','открой файл Firefox.txt',
                       'напиши фразу “запусти Firefox”','не открывай Firefox, открой VS Code',
                       'как открыть приложение Firefox?', 'запусти Firefox или Kate'):
            self.assertIsNone(route(phrase),phrase)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.e = Engine(Path(tmp.name))
        self.addCleanup(self.e.close)
        self.root = Path(tmp.name)/'Desktop'
        self.root.mkdir()
        setup(self.e,self.root)
        self.agent = self.e.desktop
        self.windows = self.agent.windows
        self.firefox = window('org.mozilla.firefox',2)
        self.luna = window('Luna',3,True)
        self.windows.list = Mock(return_value=[self.luna,self.firefox])
        self.windows._query = Mock()
        self.e.screen = Mock(source=1,geometry=None,stop_event=Event())
        from luna.capture import Frame
        from time import monotonic
        self.e.screen.collect.return_value = [Frame(b'test',1,monotonic(),1,(10,10),self.e.screen.stop_event)]
        self.agent.vision = Mock()
        self.agent.vision.analyze.return_value = 'Описание'

    def test_inventory(self):
        populate(self.root)
        (self.root/'last.txt').touch()
        answer,_ = ask(self.e,'какие файлы ты видишь на рабочем столе?')
        self.assertCountEqual(answer.splitlines(),[p.name for p in self.root.iterdir() if p.is_file()])
        self.e.screen.collect.assert_not_called()
        self.windows.list.assert_not_called()
        self.assertIsNone(route('какие файлы ты видишь слева на рабочем столе?'))

    def test_aliases(self):
        for q in ('нажми альт таб','нажми alt + Tab','Альт+Tab','алт-таб','ALT TAB',
                  'Луна, пожалуйста, нажми альт плюс таб!','жми Alt таб','переключи окно','нажми альттаб','Luna,  нажми ALTtab'):
            self.assertEqual(route(q),('remote','alt-tab'),q)
        for q in ('Альт шифт таб','нажми alt + шифт + Tab'):
            self.assertEqual(route(q),('remote','alt-shift-tab'),q)
        for q in ('не нажимай альт таб','если нажми alt tab','как нажать Alt+Tab?',
                  'что делает Alt+Tab','«нажми альт таб»','нажми альт таб и закрой окно'):
            self.assertIsNone(route(q),q)

    def test_switch_no_portal(self):
        self.e.access.settings().setValue('control',True)
        low = window('other',1)
        skip = dict(window('skip',4),eligible=False)
        items = [low,self.firefox,self.luna,skip]
        self.windows.list.return_value = items
        def focus(data):
            for w in items:
                w['active'] = data['focus']==w['id']
        self.windows._query.side_effect = focus
        with patch('luna.windows.subprocess.Popen',side_effect=AssertionError('portal')):
            self.assertIn('firefox',ask(self.e,'нажми альт таб')[0])
            self.windows._query.assert_called_once_with(dict(focus='2',pid=2,before='3'))
            self.assertIn('other',ask(self.e,'альт шифт таб')[0])
        self.e.approve.assert_not_called()

    def test_deny_then_retry(self):
        for q in ['нажми альт таб','нажми alt + tab']:
            with self.assertRaises(SwitchNotSent):
                ask(self.e,q)
        self.assertEqual(self.e.approve.call_count,2)
        self.windows._query.assert_not_called()

    def test_titles(self):
        self.windows.list.return_value += [dict(window('Firefox',4),minimized=True),dict(window('editor',5),title='Firefox')]
        for name in ('Firefox','фаер фоксе','файрфоксе','Фаерфоксе','Файерфоксе'):
            answer,source = ask(self.e,'что у меня открыто в '+name+'?')
            self.assertEqual(source,'Окна KWin')
            self.assertEqual(answer,'Firefox · Test 2\nFirefox · Test 4 (свёрнуто)')
        self.assertIn('Фоновые',ask(self.e,'Какие вкладки открыты в Firefox?')[0])
        self.assertIn('Какое окно',ask(self.e,'Опиши страницу в Firefox')[0])
        self.e.screen.collect.assert_not_called()
        self.windows._query.assert_not_called()

    def test_page(self):
        def focus(*args):
            self.luna['active'] = False
            self.firefox['active'] = True
        self.agent.controller.activate = Mock(side_effect=focus)
        self.assertIn('Описание',ask(self.e,'Что написано в Фаер Фоксе?')[0])
        self.agent.controller.activate.assert_called_once()
        self.agent.vision.analyze.assert_called_once()
        self.e.screen.source = 2
        self.e.screen.source_name = 'Окно'
        self.assertIn('Монитор',ask(self.e,'Опиши страницу в Firefox')[0])
        self.agent.controller.activate.assert_called_once()

    @patch('luna.windows.WindowManager.show_desktop')
    def test_restores_before_analysis(self,show):
        self.e.approve.return_value = True
        show.side_effect = [False,None,True,True,None]
        def analyze(*args):
            self.assertEqual(show.call_args_list,[call(),call(True),call(),call(),call(False)])
            return 'Описание'
        self.agent.vision.analyze.side_effect = analyze
        self.assertEqual(ask(self.e,'Покажи весь рабочий стол')[0],'Описание')
        self.assertIs(self.e.screen.collect.call_args.kwargs['expected_session'],self.e.screen.stop_event)

    @patch('luna.windows.WindowManager.show_desktop')
    def test_restore_on_cancel(self,show):
        self.e.approve.return_value = True
        show.side_effect = [False,None,True,None]
        self.e.screen.collect.side_effect = [self.e.screen.collect.return_value,InterruptedError]
        with self.assertRaises(InterruptedError):
            ask(self.e,'Опиши рабочий стол целиком')
        self.assertEqual(show.call_args,call(False))
        self.agent.vision.analyze.assert_not_called()

    @patch('luna.windows.WindowManager.show_desktop',return_value=True)
    def test_leave_visible(self,show):
        self.e.approve.return_value = True
        ask(self.e,'Покажи весь рабочий стол')
        self.assertEqual(show.call_args_list,[call()]*3)

    @patch('luna.windows.WindowManager.show_desktop')
    def test_stopped_before_toggle(self,show):
        self.agent.vision.warmup.side_effect = lambda _: self.e.screen.stop_event.set()
        with self.assertRaises(InterruptedError):
            ask(self.e,'Покажи весь рабочий стол')
        show.assert_not_called()

    def test_focus_changed(self):
        self.e.approve.return_value = True
        with self.assertRaises(SwitchNotSent):
            self.agent.controller.remote('alt-tab',lambda:False,expected='another')
        self.windows._query.assert_not_called()

    def test_page_lost_focus(self):
        self.agent.controller.activate = Mock()
        self.assertIn('потеряло фокус',ask(self.e,'Посмотри в Firefox')[0])
        self.agent.vision.analyze.assert_not_called()
