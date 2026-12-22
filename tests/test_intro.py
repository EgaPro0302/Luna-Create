from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import QSettings
from luna.audio import samples
from luna.startup import preferences,timeline


class Timeline(unittest.TestCase):
    def test_instant(self):
        for t in (0,1.5,4.5,6,8):
            self.assertEqual(timeline(t,.6),t)

    def test_delayed(self):
        self.assertEqual(timeline(12,None),4.5)
        self.assertEqual(timeline(12,12),4.5)
        self.assertAlmostEqual(timeline(14.4,12),6.9)
        self.assertGreater(timeline(48,None),6.9)

    def test_audio(self):
        for name,duration in [('rise',6.28),('glide',3.5),('file',.16),('send',.16),('done',.16)]:
            data=samples(name)
            self.assertAlmostEqual(len(data)/192000,duration)
            self.assertTrue(any(data))

    def test_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'window.ini')
            settings=QSettings(path,QSettings.IniFormat)
            self.assertFalse(preferences(settings)['uiAudio'])
            settings.setValue('effects/launch',False)
            settings.setValue('effects/quality',2)
            settings.sync()
            saved=preferences(QSettings(path,QSettings.IniFormat))
            self.assertFalse(saved['launch'])
            self.assertEqual(saved['quality'],2)

    def test_synthetic_audio(self):
        from luna.chimes import synthesize
        for name,duration in [('rise',6.28),('glide',3.5)]:
            data=synthesize(name)
            self.assertAlmostEqual(len(data)/192000,duration)
            self.assertTrue(any(data))
