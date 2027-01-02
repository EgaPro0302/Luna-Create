from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch,Mock
from benchmarks.desktop_p0 import Engine,setup,ask
from luna import sequence26,session26,goals26,assist26
from luna.storage import database
from luna.memory import remember


class Sequences(TestCase):
    def setUp(self):
        self.home=Path(self.enterContext(TemporaryDirectory()))
        self.e=e=Engine(self.home)
        self.addCleanup(e.close)
        setup(e,self.home)
        e.access.settings().setValue('control',True)
        e.access.settings().setValue('internet','auto')
        e.desktop.controller.launch=Mock(return_value='подтверждено')
        self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))

    def test_scoped_plan(self):
        parse=sequence26.decompose
        self.assertEqual([x.kind for x in parse('Открой браузер и калькулятор, затем сверни браузер')],['app','window'])
        self.assertEqual([x.kind for x in parse('Запусти YouTube, поищи ролик про фотосинтез, включи первый и поставь громкость плеера 18%')],['site','video','player','player'])
        for q in ('не открывай Kate и Firefox','открой файл «А и включи В»',
                  'открой Kate или Dolphin, затем сверни его','Открой браузер и купи билет',
                  'открой браузер и включи музыку, если я разрешу',
                  'Если я скажу открой сайт, затем открой Firefox'):
            self.assertFalse(parse(q),q)

    def test_wait_and_resume(self):
        e=self.e
        with patch('luna.web.public_ip'),patch('luna.browser.exchange',side_effect=[
                dict(state='ready',ref={'tab':1}),dict(state='created',ref={'tab':2},before={'tab':1}),
                dict(state='permission'),dict(state='verified')]) as rpc:
            ask(e,'открой YouTube, затем запусти Kate')
            self.assertEqual(e.outcome,'waiting')
            e.desktop.controller.launch.assert_not_called()
            ask(e,'Продолжи')
            self.assertEqual(e.outcome,'ok')
            e.desktop.controller.launch.assert_called_once()
            self.assertEqual([x.args[0]['op'] for x in rpc.call_args_list],['observe','visit','verify','verify'])

    def test_no_followup_without_verified_effect(self):
        e=self.e
        with patch('luna.goals26.handle',side_effect=lambda *a: setattr(e,'outcome','unknown') or 'не подтверждено'):
            ask(e,'Открой YouTube и запусти Kate')
            self.assertEqual(e.outcome,'unknown')
            e.desktop.controller.launch.assert_not_called()

    def test_no_step_after_stop(self):
        stopped=[]
        e=self.e
        def handler(*args):
            stopped.append(True)
            return 'готово'
        with patch('luna.goals26.handle',side_effect=handler):
            with self.assertRaises(InterruptedError):
                ask(e,'Открой ВК и запусти Kate',cancel=lambda:bool(stopped))
            e.desktop.controller.launch.assert_not_called()

    def test_two_proposals(self):
        e=self.e
        e.start=Mock()
        with patch('luna.engine.serving',return_value=nullcontext(None)),patch('luna.tools.complete',side_effect=[
                '{"intent":"shell","subject":"id"}','{"intent":"application","subject":"Kate"}',
                '{"intent":"application","subject":"Dolphin"}']) as model:
            self.assertIn('Kate',ask(e,'Мне нужна программа Kate, затем мне нужна программа Dolphin')[0])
            self.assertEqual(model.call_count,2)
            ask(e,'да',chat=2)
            e.desktop.controller.launch.assert_not_called()
            self.assertIn('Dolphin',ask(e,'да')[0])
            self.assertEqual(model.call_count,3)
            self.assertEqual(e.desktop.controller.launch.call_count,1)
            ask(e,'да')
            self.assertEqual([x.args[0] for x in e.desktop.controller.launch.call_args_list],['kate','dolphin'])

    def test_revoked_plan(self):
        e=self.e
        e.start=Mock()
        with patch('luna.engine.serving',return_value=nullcontext(None)),patch('luna.tools.complete',return_value=
                '{"intent":"application","subject":"Kate"}'):
            ask(e,'Мне нужна программа Kate, затем открой ВК')
            e.access.revoke()
            ask(e,'да')
            e.desktop.controller.launch.assert_not_called()
            self.assertEqual(e.outcome,'cancelled')

    def test_diagnostics(self):
        e=self.e
        ask(e,'не открывай браузер')
        self.assertFalse(e.dialogue.traces)
        e.dialogue.tracing=True
        e.access.set_rule('network','deny')
        ask(e,'Открой ВК')
        record=e.dialogue.traces[-1].describe()
        self.assertIn('forbidden',record)
        self.assertNotIn('ВК',record)
        self.assertNotIn('vk.ru',record)
        for i in range(45):
            ask(e,'не открывай секрет')
        self.assertEqual(len(e.dialogue.traces),40)
        self.assertNotIn('секрет',str(e.dialogue.traces))

    def test_only_facts(self):
        db=database(self.home)
        try:
            remember(db,'Я люблю зиму')
            db.execute("INSERT INTO facts(category,body) VALUES('Факты','пароль: BADVALUE')")
            db.commit()
            answer=ask(self.e,'Покажи, что ты обо мне запомнила')[0]
            self.assertIn('зиму',answer)
            self.assertNotIn('BADVALUE',answer)
        finally:
            db.close()

    def test_screen_help_is_read_only(self):
        for q in ('Что означает эта ошибка?', 'Куда мне сейчас идти?', 'Что нужно сделать для этого задания?',
                  'Где здесь находятся настройки?'):
            self.assertIn('окно',ask(self.e,q)[0])
            self.assertEqual(self.e.outcome,'waiting')
            self.assertFalse(self.e.effect_requested)
        self.assertIn('Настройки',assist26.advice('settings','Настройки\nпароль: secret')[0])

    def test_amendment(self):
        ask(self.e,'Открой хром, хотя нет, лучше фаерфокс')
        self.e.desktop.controller.launch.assert_called_once()
        self.assertEqual(self.e.desktop.controller.launch.call_args.args[0],'firefox')

    def test_bad_model_target_never_enters_legacy_planner(self):
        state=self.e.dialogue.state((self.home,1,self.e.tool_root))
        with patch('luna.tools.complete',return_value='{"intent":"chat","subject":""}') as model:
            reply=goals26.infer(self.e,None,'Мне бы найти файлы с именем Расписание',state,
                               lambda:False,Mock())
            self.assertEqual(model.call_count,2)
            self.assertIn('Уточни',reply)
            self.assertNotIn('proposed_goal',state)
            self.assertEqual(self.e.outcome,'waiting')

    def test_missing_app_and_folder_guard(self):
        (self.home/'Пример').mkdir()
        ask(self.e,'Удали папку Пример')
        self.assertEqual(self.e.outcome,'unavailable')
        self.assertTrue((self.home/'Пример').exists())
        ask(self.e,'Открой программу НеУстановлена005')
        self.assertEqual(self.e.outcome,'not_found')
        self.e.start.assert_not_called()
        self.e.desktop.controller.launch.assert_not_called()

    def test_power_verb(self):
        from luna.intent26 import normalize
        self.assertEqual(normalize('включи Kate'),'запусти Kate')
        self.assertEqual([x.kind for x in sequence26.decompose('Включи терминал и сверни его')],['app','window'])
        for q in ('выключи Kate','включи музыку','включи «Kate»','включи файл Kate'):
            self.assertEqual(normalize(q),q)

    def test_choice(self):
        e=self.e
        reply=ask(e,'Открой терминал или калькулятор')[0]
        self.assertIn('терминал или калькулятор',reply)
        e.desktop.controller.launch.assert_not_called()
        ask(e,'калькулятор')
        e.desktop.controller.launch.assert_called_once()

    def test_numbers(self):
        self.assertEqual(ask(self.e,'Чему равно (12 + 6) * 3? Только число.')[0],'54')

    def test_named_navigation(self):
        self.e.approve=Mock(return_value=True)
        e=self.e
        win=dict(app='Палитра',title='Цвет',id='A',pid=888,active=True,minimized=False,resource='Палитра')
        with patch.object(e.desktop.windows,'list',return_value=[win]),patch('luna.fields26.version',return_value=1),patch('luna.fields26.observe',return_value={'Настройки':True}) as obs:
            self.assertIn('Настройки',ask(e,'Какие есть кнопки в окне Палитра?')[0])
            win['pid']+=1
            self.assertIn('изменилось',ask(e,'Открой настройки в Палитре')[0])
            self.assertIn('Сначала',ask(e,'Открой настройки в Палитре')[0])
            obs.assert_called_once()
