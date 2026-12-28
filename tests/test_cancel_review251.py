"""Synthetic file and socket identities. No external process, portal, or model."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import socket
from unittest import TestCase
from unittest.mock import Mock, patch

from luna import qwen35, vision
from luna.engine import Engine
from luna.file_tools import stamp
from luna.local_stream import Request, Stream
from luna.resources import GIB


class WeightIdentity(TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.a, self.b = root/'a.gguf', root/'b.gguf'
        self.a.write_bytes(b'AAAA')
        self.b.write_bytes(b'BBBB')
        self.good = sha256(b'BBBB').hexdigest()

    def substitute_during_open(self):
        # The path's stat before and after the hash agrees, but the file
        # opened for hashing is different. Never spawn the model here.
        original = Path.open
        def redirected(path, *args, **kwargs):
            return original(self.b if path == self.a else path, *args, **kwargs)
        return patch.object(Path, 'open', redirected)

    def test_hash_stream_must_match_pinned_file(self):
        component = qwen35.Component('fixture', self.a, 4, self.good)
        engine = Engine(model=qwen35.PROFILE)
        self.addCleanup(engine.close)
        with patch.object(qwen35, 'MODEL', component), self.substitute_during_open(), \
                patch('luna.resources.memory', return_value={'MemAvailable': 8*GIB}), \
                patch('luna.engine.subprocess.Popen', side_effect=AssertionError) as spawn:
            with self.assertRaises(ValueError):
                engine.start()
            spawn.assert_not_called()
            self.assertIsNone(engine.verified)

    def test_change_during_read_rejected_even_if_digest_matches(self):
        component = qwen35.Component('fixture', self.b, 4, self.good)
        def change():
            self.b.write_bytes(b'next')
            return False
        with self.assertRaises(ValueError):
            component.verify(change)

    def test_hash_stream_must_match_projector_and_cache(self):
        expected = (stamp(self.b.stat()), stamp(self.a.stat()))
        with patch.object(vision, 'WEIGHTS', [(self.b,self.good),(self.a,self.good)]), \
                patch.object(vision, '_verified', None), \
                patch.object(Path, 'read_text', return_value='MemAvailable: 8294400 kB'):
            with self.substitute_during_open(), self.assertRaises(ValueError):
                vision.verify(lambda:False, expected=expected)
            self.assertIsNone(vision._verified)
            self.a.write_bytes(b'BBBB')
            vision.verify(lambda:False)
            # A previously verified digest cannot authorize a different
            # revision passed by the about-to-start server.
            with self.assertRaises(ValueError):
                vision.verify(lambda:False, expected=expected[::-1])


class ConnectionOwnership(TestCase):
    def test_late_stop_does_not_close_next_socket(self):
        engine = Engine()
        self.addCleanup(engine.close)
        old = Request(engine,lambda:False)
        engine.active = Request(engine,lambda:False)
        left, right = socket.socketpair()
        with left, right:
            engine.active.socket = engine.stream_socket = left
            old.stop()
            left.sendall(b'x')
            right.settimeout(.5)
            self.assertEqual(right.recv(1), b'x')

    def test_cancel_between_headers_and_body_sends_no_body(self):
        engine = Engine()
        self.addCleanup(engine.close)
        owner = Request(engine, lambda:False)
        owner.generating = True
        raw = Mock()
        stream = Stream(raw,owner)
        stream.write(b'POST /completion HTTP/1.1\r\n')
        owner.stop()
        with self.assertRaises(InterruptedError):
            stream.write(b'{}')
        raw.write.assert_called_once()
        self.assertFalse(owner.sent)
