"""Integration boundaries with simulated OS, screen and model. No real effects."""
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from luna.engine import Engine
from luna.access import Access
from luna.desktop import DesktopAgent
from luna.choices26 import read
from luna.tools import perform

class MatrixTests(TestCase):
    def setUp(self):
        p=Path(self.enterContext(TemporaryDirectory()))
        self.root=root=p/'target'
        root.mkdir()
        (root/'demo.txt').write_text('Demo')
        self.e=e=Engine(p)
        self.addCleanup(e.close)
        e.tool_root=str(root)
        e.access=Access(p)
        e.access.grant(root)
        e.access.settings().setValue('control',True)
        e.desktop=DesktopAgent(e)
        e.desktop.inventory.root=root
        e.approve=Mock(return_value=False)
        e.start=Mock(side_effect=ValueError('Model not available'))
        e.desktop.controller.stop.wait=Mock()
        e.desktop.windows.list=Mock(return_value=[dict(app='firefox',resource='firefox',pid=100,
            active=True,id='A',title='Unknown private title',minimized=False)])
        self.enterContext(patch('luna.applications.default_browser',return_value='firefox'))

    def ask(self,q,chat=1):
        output=[]
        try:
            self.e.answer([],q,[],(chat,False),output.append,Mock(),lambda:False)
        except ValueError:
            pass
        return ''.join(output)

    def test_control_open(self):
        self.e.access.set_rule('control','deny')
        with patch('PySide6.QtCore.QProcess.startDetached',return_value=(True,1)) as proc:
            self.ask('Открой файл demo.txt')
            proc.assert_not_called()

    def test_screen(self):
        self.e.access.set_rule('screen','deny')
        with patch('luna.vision.inspect_screen',return_value='frame') as inspect:
            self.ask('Что написано на экране?')
            inspect.assert_not_called()

    def test_network_reload(self):
        self.e.access.set_rule('network','deny')
        with patch('luna.browser.exchange',return_value={'state':'requested'}) as b:
            self.ask('обнови страницу')
            b.assert_not_called()

    def test_old_path_for_switch(self):
        self.e.access.set_rule('browser','deny')
        with patch.object(self.e.desktop.controller,'remote',return_value='OK') as remote:
            self.ask('открой предыдущую вкладку')
            remote.assert_not_called()

    def test_browser_title(self):
        self.e.access.set_rule('browser','deny')
        self.assertNotIn('Unknown private title',self.ask('какая вкладка активна в Firefox?'))

    def test_unknown_title_no_false_ok(self):
        self.e.desktop.windows.list.return_value=[]
        self.ask('какая вкладка активна в Firefox?')
        self.assertNotEqual(self.e.outcome,'ok')

    def test_stale_resume(self):
        for msg,chat in [('отмена',1),('Забудь, где я слушаю музыку',2)]:
            with self.subTest(msg=msg), patch('luna.navigator26.music') as play:
                def mock(e,*args):
                    e.outcome='waiting' if play.call_count==1 else 'ok'
                    return e.outcome
                play.side_effect=mock
                self.ask('Включи музыку из моих лайков в саундклауде в браузере')
                self.ask(msg,chat)
                self.ask('продолжи')
                play.assert_called_once()
                self.assertFalse(read(self.e.access))

    def test_wrong_operand(self):
        e=self.e
        e.request_id='R1'
        for tool,path,value,msg in [
            ('read_file','demo.txt','','прочитай a.txt и запиши в demo.txt'),
            ('create_file','b.txt','','создай файл a.txt со строкой «b.txt»'),
            ('read_file','demo.txt','','расскажи о формате demo.txt'),
            ('rename_file','demo.txt','work.txt','переименуй demo.txt в test.txt, потом найди work.txt'),
        ]:
            with self.subTest(msg=msg),patch('luna.tools.complete',return_value=json.dumps(dict(tool=tool,path=path,value=value))):
                out=[]
                try:
                    perform(e,None,msg,1,out.append,Mock(),lambda:False)
                except ValueError:
                    pass
                self.assertNotIn('Demo',''.join(out))
                if tool=='read_file':
                    self.assertNotIn('demo.txt', ''.join(out))
                self.assertEqual(list(self.root.iterdir()),[self.root/'demo.txt'])
