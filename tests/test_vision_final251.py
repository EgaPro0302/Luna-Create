"""Synthetic frame lifetime checks. No portal session or real inference."""
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase
from unittest.mock import MagicMock, patch

from luna.access import Access
from luna.capture import Frame, ScreenCaptureManager
from luna.vision import StaleFrame, VisionEngine


class FinalVisionChecks(TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.access = Access(root)
        self.screen = ScreenCaptureManager(self.access)
        self.addCleanup(self.screen.stop, shutdown=True)
        self.screen.source = 1
        self.host = MagicMock(access=self.access, screen=self.screen)
        self.host.vision.process.poll.return_value = None
        self.frames = [Frame(b'fixture', i, monotonic(), 1, (20, 20), self.screen.stop_event)
                       for i in (1, 2)]
        for frame in self.frames:
            frame.generation = self.screen.generation

    def test_oldest_frame_expires_during_load(self):
        def loaded(*_):
            self.frames[0].sampled -= 4
        self.host.vision.start.side_effect = loaded
        with patch('luna.vision.describe') as vlm, self.assertRaises(StaleFrame):
            VisionEngine(self.host).respond(['A', 'B'], 'Сравни', MagicMock(), lambda: False,
                                            frames=self.frames)
        vlm.assert_not_called()
        self.host.preview.assert_not_called()
        self.assertIsNone(self.screen.analysis)

    def test_revoke_before_stream_delivery(self):
        def revoked(client, image, question, stream_piece, **kwargs):
            self.access.revoke()
            stream_piece('late')
            return 'late'
        with patch('luna.vision.describe', side_effect=revoked) as vlm, self.assertRaises(InterruptedError):
            VisionEngine(self.host).respond(['A'], 'Показание', MagicMock(), lambda: False,
                                            frames=self.frames[:1])
        vlm.assert_called_once()
        self.host.preview.assert_not_called()
        self.assertIsNone(self.screen.analysis)

    def test_source_and_generation_rechecked_after_load(self):
        for field in ('source', 'generation'):
            original = getattr(self.screen, field)
            def loaded(*_):
                setattr(self.screen, field, original + 1)
            with self.subTest(field=field), patch('luna.vision.describe') as vlm:
                self.host.vision.start.side_effect = loaded
                try:
                    with self.assertRaises(InterruptedError):
                        VisionEngine(self.host).respond(['A'], 'Показание', MagicMock(), lambda: False,
                                                        frames=self.frames[:1])
                    vlm.assert_not_called()
                    self.host.preview.assert_not_called()
                    self.assertIsNone(self.screen.analysis)
                finally:
                    setattr(self.screen, field, original)
