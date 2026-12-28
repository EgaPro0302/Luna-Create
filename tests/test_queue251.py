import unittest
from unittest.mock import Mock
from luna.ui import Window

class ExportOwnership(unittest.TestCase):
    def test_export_never_takes_an_enter(self):
        for error in ('','Ошибка записи'):
            for closing in (False,True):
                w=Mock(closing=closing,intro=None)
                w.export_job=Mock(error=error,args=('example.txt',))
                w.sender.return_value=w.export_job
                pending=w.pending_enter=(w.enter_scope(),42)
                Window.export_done(w)
                self.assertIs(w.pending_enter,pending)
                w.send.assert_not_called()
                self.assertEqual(w.close.called,closing)
