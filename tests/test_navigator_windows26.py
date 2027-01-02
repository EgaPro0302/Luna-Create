from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from benchmarks.desktop_p0 import Engine,ask,setup
from luna.windows import WindowManager


class Caption(TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory()))
        self.e=Engine(root)
        self.addCleanup(self.e.close)
        setup(self.e,root)
        self.w=self.e.desktop.windows
        self.e.desktop.controller.stop.wait=Mock()
        self.editor=dict(app='org.kde.kate',resource='kate',pid=30,id='B',title='Проект Ёлка.txt — Kate',
                         active=False,minimized=False,output='one',fullscreen=False)
        self.items=[dict(self.editor,app='Luna',resource='Luna',pid=20,id='A',title='Дом',active=True),
                    self.editor]
        self.query=self.enterContext(patch.object(self.w,'_query',side_effect=self.focus))
        self.e.access.settings().setValue('control',True)

    def focus(self,target=None):
        if target:
            for w in self.items:
                w['active']=target['focus']==w['id']
        return self.items

    def test_fragment_read_only_then_focus(self):
        reply=ask(self.e,'В каком окне открыт «проект елка»?')[0]
        self.assertIn(self.editor['title'],reply)
        self.assertTrue(self.items[0]['active'])
        self.assertFalse(any(c.args for c in self.query.call_args_list))
        ask(self.e,'Переключись на окно Ёлка')
        self.assertTrue(self.editor['active'])
        self.e.start.assert_not_called()

    def test_ambiguity_and_exact_id(self):
        self.items.append(dict(self.editor,id='C',title='Ёлка — приложение'))
        with self.assertRaisesRegex(ValueError,'Несколько'):
            self.w.match(self.items,'елка',fragment=True)
        self.assertIs(self.w.match(self.items,'B',fragment=True),self.editor)
        with self.assertRaisesRegex(ValueError,'не найдено'):
            self.w.match(self.items,'Ёлка')
        with self.assertRaisesRegex(ValueError,'не найдено'):
            self.w.match(self.items,'ПР',fragment=True)

    def test_no_spoofed_application(self):
        self.editor['title']='Firefox'
        with self.assertRaisesRegex(ValueError,'не найдено'):
            WindowManager.match(self.items,'firefox',fragment=True)

    def test_stale_after_permission(self):
        self.e.access.settings().setValue('control',False)
        def approve(*_):
            self.editor['title']='Сдано'
            return True
        self.e.approve=approve
        with self.assertRaises(ValueError):
            ask(self.e,'Переключись на окно Ёлка')
        self.assertFalse(any(c.args for c in self.query.call_args_list))

    def test_browser_denial(self):
        self.editor.update(app='org.mozilla.firefox',resource='firefox')
        self.e.access.set_rule('browser','deny','firefox')
        with self.assertRaisesRegex(ValueError,'запрещено'):
            ask(self.e,'Переключись на окно Ёлка')
        self.assertNotIn(self.editor['title'],ask(self.e,'В каком окне открыт проект Ёлка?')[0])
        self.assertFalse(any(c.args for c in self.query.call_args_list))
