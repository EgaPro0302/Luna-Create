"""The same validator and proposal-only retry on all three supported profiles."""
import json
from unittest import TestCase
from unittest.mock import patch,Mock
from tempfile import TemporaryDirectory
from pathlib import Path
from luna.config import profiles
from luna.tools import validate_call,plan,perform,RULES,TOOLS
from luna.intent26 import normalize,explain_only
from benchmarks.desktop_p0 import Engine,setup

class Validator(TestCase):
    def test_strict_schema(self):
        self.assertEqual(set(RULES),set(TOOLS))
        for tool,path,msg in [('create_file','чужой.txt','создай файл мой.txt'),
                            ('read_file','план.txt','прочитай «Отчёт план.txt»'),
                            ('create_file','abc.txt','создай папку abc.txt'),
                            ('get_desktop_screenshot','','мне нравятся окна'),
                            ('list_directory','.','как работают списки файлов?'),
                            ('read_file','../секрет','прочитай ../секрет')]:
            with self.subTest(tool=tool),self.assertRaises(ValueError):
                validate_call(dict(tool=tool,path=path,value=''),msg)

    def test_proposal_repair(self):
        good=json.dumps(dict(tool='read_file',path='Два слова.txt',value=''))
        for model in profiles():
            for payload in ('{bad','[]','{"tool":"unknown","path":"","value":""}',
                            '{"tool":"chat","path":"","path":"","value":""}',
                            '{"tool":"read_file","path":1,"value":""}'):
                with self.subTest(model=model,payload=payload),patch('luna.tools.complete',side_effect=[payload,good]) as fn:
                    result=plan(None,model,'Прочитай «Два слова.txt»')
                    self.assertEqual(result['path'],'Два слова.txt')
                    self.assertEqual(fn.call_count,2)
                    self.assertNotIn(payload,fn.call_args.args[2][1]['content'])

    def test_stop_after_invalid(self):
        for model in profiles():
            stopped=Mock(side_effect=[False,True])
            with self.subTest(model=model),patch('luna.tools.complete',return_value='?') as fn,self.assertRaises(InterruptedError):
                plan(None,model,'Создай файл one.txt',cancelled=stopped)
            fn.assert_called_once()

    def test_revoke_all_profiles(self):
        for model in profiles():
            with TemporaryDirectory() as tmp:
                folder=Path(tmp)
                root=folder/'один два'
                root.mkdir()
                e=Engine(folder,model=model)
                try:
                    setup(e,root)
                    def approve(*args):
                        e.access.revoke()
                        return True
                    e.approve=approve
                    with self.assertRaises((ValueError,InterruptedError)):
                        e.answer([],'создай файл abc.txt',[],(1,False),Mock(),Mock(),lambda:False)
                    self.assertFalse(list(root.iterdir()))
                finally:
                    e.close()

    def test_language(self):
        for text in ('otkroy brauzer','jnrhjq ,hfepth','открой браузер','пж открйо бразуер'):
            self.assertEqual(normalize(text),'открой браузер')
        self.assertEqual(normalize('пж naidi файл «New File  Ё.txt»'),'найди файл «New File  Ё.txt»')
        for q in ('если я скажу «открой Firefox»','не открывай браузер, просто объясни, как его открыть',
                  'как запустить редактор','подскажи, как создать папку'):
            self.assertTrue(explain_only(q))
