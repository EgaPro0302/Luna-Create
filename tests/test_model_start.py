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
        self.enterContext(patch('luna.engine.binding.pinned')).return_value.__enter__.return_value=(5,)
        self.enterContext(patch('luna.engine.binding.attest',return_value=None))
        self.enterContext(patch("luna.local_stream.Slots"))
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

    def mock_server(self, props):
        self.engine.model = qwen35.PROFILE
        self.enterContext(patch.object(qwen35.Component, 'verify'))
        process = self.spawn.return_value
        process.poll.return_value = None
        process.wait.side_effect = lambda *_: setattr(process.poll, 'return_value', 0)
        client = self.enterContext(patch.object(self.engine, 'client')).return_value.__enter__.return_value
        def reply(path, timeout):
            data = {'/health': {}, '/v1/models': {'data': [{'id': self.engine.model}]}, '/props': props}
            response = Mock(is_success=True)
            response.raise_for_status.return_value = response
            response.json.return_value = data[path]
            return response
        client.get.side_effect = reply
        return process

    def test_invalid_props_cleanup_and_retry(self):
        props = {}
        process = self.mock_server(props)
        with self.assertRaisesRegex(RuntimeError, 'параметры'):
            self.engine.start()
        process.terminate.assert_called_once()
        process.wait.assert_called_once()
        self.assertIsNone(self.engine.identity)
        props['default_generation_settings'] = {'n_ctx': self.engine.requested}
        self.spawn.return_value = Mock()
        self.spawn.return_value.poll.return_value = None
        self.engine.start()
        self.engine.start()
        self.assertEqual(self.spawn.call_count, 2)
        self.assertIsNotNone(self.engine.identity)

    def test_wrong_context_never_committed(self):
        process = self.mock_server({'default_generation_settings': {'n_ctx': 1}})
        with self.assertRaisesRegex(RuntimeError, 'токенов'):
            self.engine.start()
        self.assertIsNone(self.engine.identity)
        self.assertEqual(self.engine.limit, self.engine.requested)
        process.wait.assert_called_once()

    def test_cancel_during_start(self):
        process = self.mock_server({})
        with self.assertRaises(InterruptedError):
            self.engine.start(Mock(side_effect=[False, False, True]))
        process.wait.assert_called_once()
        self.assertIsNone(self.engine.identity)

    def test_client_failure_reaps_server(self):
        process = self.mock_server({})
        self.engine.client.side_effect = OSError('client')
        with self.assertRaisesRegex(OSError, 'client'):
            self.engine.start()
        process.wait.assert_called_once()
        self.assertIsNone(self.engine.identity)

    def test_cancel_after_handshake(self):
        process = self.mock_server({'default_generation_settings': {'n_ctx': self.engine.requested}})
        with self.assertRaises(InterruptedError):
            self.engine.start(Mock(side_effect=[False, False, False, True]))
        process.wait.assert_called_once()
        self.assertIsNone(self.engine.identity)

    def test_timeout_during_shutdown(self):
        import subprocess
        process = self.mock_server({})
        process.wait.side_effect = [subprocess.TimeoutExpired('llama-server', 3), 0]
        with self.assertRaisesRegex(RuntimeError, 'параметры'):
            self.engine.start()
        process.kill.assert_called_once()
        self.assertEqual(process.wait.call_count, 2)
        process.poll.return_value = 0

    def test_return_to_profile_rechecks_process_but_not_unchanged_files(self):
        from luna.config import MODEL
        light = self.root / 'qwen.gguf'
        with light.open('wb') as f:
            f.truncate(1117320736)
        fake = self.root / 'max.gguf'
        fake.write_bytes(b'v1')
        self.mock_server({'default_generation_settings': {'n_ctx': self.engine.requested}})
        with patch.object(qwen35,'MODEL',qwen35.Component(fake.name,fake,2,'a'*64)), \
                patch.object(qwen35.Component, 'verify') as verify, \
                patch('luna.engine.binding.attest',return_value={'confirmed':True}) as attest:
            for profile in (qwen35.PROFILE,MODEL,qwen35.PROFILE):
                self.engine.model=profile
                self.spawn.return_value=Mock()
                self.spawn.return_value.poll.return_value=None
                self.engine.start()
                self.engine.stop()
            self.assertEqual(verify.call_count,2)
            self.assertEqual(attest.call_count,3)
            fake.rename(fake.with_suffix('.old'))
            fake.write_bytes(b'v2')
            verify.side_effect=ValueError('digest')
            with self.assertRaisesRegex(ValueError,'digest'):
                self.engine.start()
            self.assertEqual(verify.call_count,3)
            self.assertEqual(self.spawn.call_count,3)
