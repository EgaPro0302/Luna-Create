"""Model lifecycle tests without installed weights or external processes."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from luna import qwen35
from luna.engine import Engine
from luna.resources import GIB


class ModelStart(unittest.TestCase):
    def setUp(self):
        self.engine = Engine()
        self.addCleanup(self.engine.close)
        self.spawn = self.enterContext(patch('luna.engine.subprocess.Popen'))
        self.memory = self.enterContext(patch('luna.resources.memory', return_value={'MemAvailable': 8*GIB}))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch('luna.engine.RUNTIME', self.root))

    def test_missing_base_model(self):
        with self.assertRaisesRegex(ValueError, 'отсутствует'):
            self.engine.start()
        self.spawn.assert_not_called()

    def test_low_memory_skips_checksum(self):
        self.engine.model = qwen35.PROFILE
        self.memory.return_value = {'MemAvailable': 4*GIB}
        with patch.object(qwen35.Component, 'verify') as verify:
            with self.assertRaisesRegex(ValueError, 'RAM'):
                self.engine.start()
            verify.assert_not_called()
        self.assertIsNone(self.engine.verified)
        self.spawn.assert_not_called()

    def test_pressure_during_verification(self):
        self.engine.model = qwen35.PROFILE
        self.memory.side_effect = [{'MemAvailable': 5*GIB}, {'MemAvailable': 4*GIB}]
        with patch.object(qwen35.Component, 'verify') as verify:
            with self.assertRaisesRegex(ValueError, 'RAM'):
                self.engine.start()
            verify.assert_called_once()
        self.spawn.assert_not_called()

    def test_cancel_before_spawn(self):
        self.engine.model = qwen35.PROFILE
        with patch.object(qwen35.Component, 'verify'), self.assertRaises(InterruptedError):
            self.engine.start(Mock(side_effect=[False, True]))
        self.spawn.assert_not_called()
