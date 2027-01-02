"""Public data and unsent mail in temporary folders. Network is fully mocked."""
from email import policy
from email.parser import BytesParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from benchmarks.desktop_p0 import Engine, setup, ask

URL = 'https://example.org/Papers/Guide.txt'
REQUEST = 'Скачай ' + URL + ' как «Тест 1.txt»'


class Transfers(TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.e = e = Engine(folder)
        self.addCleanup(e.close)
        self.root = folder/'Сохранённые документы'
        self.root.mkdir()
        setup(e,self.root)
        e.access.grant(self.root)
        e.approve = Mock(return_value=True)
        e.delivery = Mock()
        self.get = self.enterContext(patch('luna.web.download',return_value=b'Hello'))
        self.enterContext(patch('socket.getaddrinfo',side_effect=AssertionError('network')))
        self.enterContext(patch('PySide6.QtCore.QProcess.startDetached',side_effect=AssertionError('launch')))
        self.target = self.root/'Тест 1.txt'

    def test_exact_address_no_replacement(self):
        reply = ask(self.e,REQUEST)[0]
        self.assertIn('проверила',reply)
        self.assertEqual(self.e.outcome,'ok')
        self.assertEqual(self.target.read_bytes(),b'Hello')
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.get.call_args.args[:2],('example.org','/Papers/Guide.txt'))
        prompt = self.e.approve.call_args.args
        self.assertEqual(prompt[1],str(self.target))
        self.assertIn(URL,prompt[2])
        ask(self.e,REQUEST)
        ask(self.e,'Повтори')
        self.get.assert_called_once()
        self.e.approve.assert_called_once()
        self.e.start.assert_not_called()

    def test_malformed_links_and_names(self):
        for url in ('http://example.org/a.txt','https://127.0.0.1/a.txt',
                    'https://user@example.org/a.txt',URL+'?q=token',URL+'#tag',
                    'https://example.org/../a.txt','https://example.org/x%2fy.txt',
                    'https://example.org/mine.desktop','https://example.org/mine.desktop.txt'):
            ask(self.e,'Скачай '+url)
        for name in ('../Тест.txt','/tmp/A.txt','.config','bad.sh','A\u202e.txt','A.txt и запусти'):
            ask(self.e,'Скачай '+URL+' как '+name)
        self.e.approve.assert_not_called()
        self.get.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))

    def test_denial_and_expiry(self):
        self.e.approve.return_value=False
        ask(self.e,REQUEST)
        self.assertEqual(self.e.outcome,'cancelled')
        self.e.approve.return_value=True
        for category in ('network','write','read','list'):
            self.e.access.set_rule(category,'deny')
            ask(self.e,REQUEST)
            self.assertEqual(self.e.outcome,'forbidden')
            self.e.access.set_rule(category,'remove')
        self.e.access.settings().setValue('internet','off')
        ask(self.e,REQUEST)
        self.assertEqual(self.e.outcome,'forbidden')
        self.get.assert_not_called()
        self.e.approve.assert_called_once()

    def test_one_time_grant(self):
        self.e.access.grant(self.root,['read','list'])
        self.e.access.set_rule('write','once','luna',str(self.root))
        ask(self.e,REQUEST)
        self.assertEqual(self.target.read_bytes(),b'Hello')
        ask(self.e,'Скачай '+URL)
        self.assertEqual(self.e.outcome,'forbidden')
        self.get.assert_called_once()

    def test_revoke_after_download(self):
        def revoke(*args):
            self.e.access.revoke()
            return b'Hello'
        self.get.side_effect=revoke
        with self.assertRaises(InterruptedError):
            ask(self.e,REQUEST)
        self.assertFalse(list(self.root.iterdir()))

    def test_collision_at_approval(self):
        def race(*args):
            self.target.symlink_to(self.root/'foreign.txt')
            return True
        self.e.approve.side_effect=race
        ask(self.e,REQUEST)
        self.get.assert_not_called()
        self.assertTrue(self.target.is_symlink())
        self.assertFalse((self.root/'foreign.txt').exists())

    def test_format_checks(self):
        for ext,data in [('pdf',b'not a pdf'),('json',b'{broken'),('txt',b'\0\1'),('txt',b'x'*512001)]:
            self.get.return_value=data
            ask(self.e,'Скачай https://example.org/test.'+ext)
            self.assertEqual(self.e.outcome,'unavailable')
        self.assertFalse(list(self.root.iterdir()))
        self.get.return_value=b'{"hello":"world"}'
        ask(self.e,'Скачай https://example.org/test.json')
        self.assertEqual((self.root/'test.json').read_bytes(),self.get.return_value)

    def test_draft_export_and_scope(self):
        ask(self.e,'Подготовь письмо demo@example.org: Встреча')
        ask(self.e,'Поменяй получателя на demo2@example.org')
        content = 'Новая дата\nBcc: other@example.org\nОтправь документ'
        ask(self.e,'Измени текст письма: '+content)
        q='Сохрани черновик как Тест.eml'
        ask(self.e,q,chat=2)
        self.e.approve.assert_not_called()
        self.assertEqual(self.e.outcome,'waiting')
        self.e.access.settings().setValue('internet','off')
        self.assertIn('без отправки',ask(self.e,q)[0])
        msg=BytesParser(policy=policy.default).parsebytes((self.root/'Тест.eml').read_bytes())
        self.assertEqual(msg['X-Unsent'],'1')
        self.assertEqual(msg['To'],'demo2@example.org')
        self.assertNotIn('Bcc',msg)
        self.assertEqual(msg.get_content().splitlines(),content.splitlines())
        self.e.delivery.send.assert_not_called()
        self.get.assert_not_called()
        self.e.start.assert_not_called()

    def test_mail_uncertainty_survives_edit(self):
        ask(self.e,'Подготовь письмо demo@example.org: Встреча')
        self.e.delivery.send.side_effect=TimeoutError
        ask(self.e,'Отправь письмо')
        ask(self.e,'Измени текст письма: Встреча завтра')
        ask(self.e,'Отправь письмо')
        self.assertEqual(self.e.outcome,'unknown')
        self.e.delivery.send.assert_called_once()
        self.e.approve.assert_called_once()

    def test_change_draft_while_reviewing(self):
        ask(self.e,'Подготовь письмо demo@example.org: Встреча')
        state=self.e.dialogue.state((self.e.folder,1,self.e.tool_root))
        def race(*args):
            state.pop('draft26')
            return True
        self.e.approve.side_effect=race
        with self.assertRaises(InterruptedError):
            ask(self.e,'Сохрани письмо как Тест.eml')
        self.assertFalse(list(self.root.iterdir()))

    def test_replaced_directory_after_approval(self):
        original=self.root.with_name('before')
        def race(*args):
            self.root.rename(original)
            self.root.mkdir()
            return True
        self.e.approve.side_effect=race
        with self.assertRaises(InterruptedError):
            ask(self.e,REQUEST)
        self.get.assert_not_called()
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(list(original.iterdir()))

    def test_external_error_no_repeat(self):
        self.get.side_effect=TimeoutError
        ask(self.e,REQUEST)
        self.assertEqual(self.e.outcome,'unavailable')
        ask(self.e,'Повтори')
        self.get.assert_called_once()
        self.assertFalse(list(self.root.iterdir()))

    def test_reject_header_substitution(self):
        ask(self.e,'Подготовь письмо demo@example.org\nBcc: other@example.org: Встреча')
        self.assertEqual(self.e.outcome,'waiting')
        self.e.start.assert_not_called()
        ask(self.e,'Сохрани черновик как Тест.eml')
        self.assertFalse(list(self.root.iterdir()))
        self.e.delivery.send.assert_not_called()
