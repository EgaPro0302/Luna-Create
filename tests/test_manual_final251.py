"""Synthetic KWin focus transitions. No live desktop or model."""
import os
from threading import Event
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from luna.executive import dispatch
from luna.windows import DesktopController


class FocusCancellation(TestCase):
    def setUp(self):
        self.active = dict(id='luna', pid=os.getpid())
        self.previous = dict(id='other', pid=os.getpid()+1, app='Test', eligible=True)
        self.windows = Mock()
        self.windows.transition = (('other', self.previous['pid']), ('luna', os.getpid()))
        self.windows.list.return_value = [self.active, self.previous]
        access = Mock(preset='custom', generation=1)
        access.settings.return_value.value.return_value = True
        self.engine = SimpleNamespace(access=access, desktop=SimpleNamespace(),
                                      request_id='focus', folder=None,
                                      outcome='ok', effect_requested=False)
        controller = self.engine.desktop.controller = DesktopController(self.engine, self.windows)
        self.enterContext(patch.object(controller.stop, 'wait', return_value=False))
        self.stop = Event()

    def focus(self):
        return dispatch(self.engine, [], 'переключись на предыдущее окно',
                        [], (1, True), Mock(), self.stop.is_set, Mock())

    def test_stop_just_after_confirmed_focus_keeps_effect_marker(self):
        # Stop arrives inside the final window observation. action() raises
        # on exit even though preceding() has already changed outcome to ok.
        def observe(_):
            if self.windows._query.called:
                self.stop.set()
                return self.previous
            return self.active
        self.windows.active.side_effect = observe
        with self.assertRaises(InterruptedError):
            self.focus()
        self.windows._query.assert_called_once()
        self.assertTrue(self.engine.effect_requested)

    def test_stale_focus_without_dispatch_is_not_an_effect(self):
        self.windows.active.return_value = self.previous
        self.assertEqual(self.focus(), 'Окна KWin')
        self.windows._query.assert_not_called()
        self.assertFalse(self.engine.effect_requested)
