from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock
from pathlib import Path,PureWindowsPath,PurePosixPath
from tempfile import TemporaryDirectory
from luna.handoff26 import Focus,Gesture,controlled_input
from benchmarks.desktop_p0 import Engine,setup,ask

class Boundary(TestCase):
    def test_platform_identity_and_intervention(self):
        for name,ident,path in [('windows',12,PureWindowsPath('C:/Мой проект/Файл 1.md')),
                                ('wayland','12',PurePosixPath('/Мой проект/Файл 1.md'))]:
            ref=Focus(name,ident,11,1,1,'display',1.25)
            self.assertEqual(path.name,'Файл 1.md')
            for change in (dict(window='other'),dict(pid=3),dict(scale=1.5),dict(human_input=2),dict(generation=2)):
                adapter=Mock()
                adapter.observe.side_effect=[ref,replace(ref,**change)]
                with self.assertRaises(InterruptedError):
                    controlled_input(adapter,ref,[Gesture('type','input',str(path)),Gesture('press','send')],
                                     lambda:True,lambda:False)
                adapter.apply_if_current.assert_called_once_with(ref,Gesture('type','input',str(path)))
                adapter.release.assert_called_once()
            device=Mock()
            with self.assertRaises(InterruptedError):
                controlled_input(device,ref,[Gesture('drag','file')],lambda:False,lambda:False)
            device.apply_if_current.assert_not_called()
            device.release.assert_called_once()

    def setUp(self):
        p=Path(self.enterContext(TemporaryDirectory()))
        self.e=e=Engine(p)
        setup(e,p)
        self.addCleanup(e.close)
        e.delivery=Mock()

    def test_send_once(self):
        e=self.e
        ask(e,'Подготовь письмо demo@example.org: Отчёт готов')
        self.assertIn('отменена',ask(e,'Отправь черновик')[0])
        e.delivery.send.assert_not_called()
        e.approve=Mock(return_value=True)
        e.delivery.send.side_effect=TimeoutError
        self.assertIn('заблокирован',ask(e,'Отправь черновик')[0])
        ask(e,'Отправь черновик')
        e.delivery.send.assert_called_once()
        e.approve.assert_called_once()
        self.assertNotIn('demo@example.org',repr(e.checkpoints))

    def test_target_changed(self):
        e=self.e
        ask(e,'Подготовь письмо demo@example.org: Отчёт готов')
        def change(*args):
            state=e.dialogue.state((e.folder,1,e.tool_root))
            state['draft26']=replace(state['draft26'],recipient='new@example.org')
            return True
        e.approve=change
        with self.assertRaises(InterruptedError):
            ask(e,'Отправь письмо')
        e.delivery.send.assert_not_called()

    def test_guided_only(self):
        self.assertIn('вручную',ask(self.e,'Введи текст в форму')[0])
        self.assertIn('левую кнопку',ask(self.e,'Перетащи файл сюда')[0])
        self.e.start.assert_not_called()
