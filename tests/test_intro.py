from pathlib import Path
import tempfile
import unittest
from PySide6.QtCore import QSettings
from luna.audio import samples
from luna.startup import preferences,timeline


class Timeline(unittest.TestCase):
    def test_instant(self):
        for t in (0,.74,1.42,2.52,2.81):
            self.assertEqual(timeline(t,.6),t)

    def test_delayed(self):
        for ready in (None,12,48):
            self.assertEqual(timeline(2.5,ready),2.5)
            self.assertEqual(timeline(2.81,ready),2.81)
            self.assertEqual(timeline(48,ready),2.81)

    def test_event_pcm(self):
        from luna.audio import read_cues
        cues = read_cues()
        self.assertEqual(len(cues['arrival']),4*192000)
        self.assertEqual(set(cues),set('arrival share-press share-ready focus send reply open close stop-press share-ended new'.split()))
        for data in cues.values():
            self.assertTrue(any(data))
            self.assertEqual(len(data)%4,0)

    def test_audio(self):
        for name,duration in [('rise',6.28),('glide',3.5),('file',.16),('send',.16),('done',.16)]:
            data=samples(name)
            self.assertAlmostEqual(len(data)/192000,duration)
            self.assertTrue(any(data))

    def test_options(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'window.ini')
            settings=QSettings(path,QSettings.IniFormat)
            self.assertTrue(preferences(settings)['uiAudio'])
            settings.setValue('effects/uiAudio',False)
            settings.setValue('effects/launch',False)
            settings.setValue('effects/quality',2)
            settings.sync()
            saved=preferences(QSettings(path,QSettings.IniFormat))
            self.assertFalse(saved['launch'])
            self.assertFalse(saved['uiAudio'])
            self.assertEqual(saved['quality'],2)

    def test_synthetic_audio(self):
        from luna.chimes import synthesize
        for name,duration in [('rise',6.28),('glide',3.5)]:
            data=synthesize(name)
            self.assertAlmostEqual(len(data)/192000,duration)
            self.assertTrue(any(data))
