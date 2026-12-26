import base64
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

import httpx
from PySide6.QtGui import QImage
from luna.vision import describe, encode, inspect_screen, NAME


class Vision(unittest.TestCase):
    def test_image_payload(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'screen.png'
            image = QImage(1920,1200,QImage.Format_RGB32)
            image.fill(0xffaa7733)
            self.assertTrue(image.save(str(path)))
            data = encode(path)
            path.unlink()
            with self.assertRaises(ValueError):
                encode(path)

        def receive(request):
            body = json.loads(request.content)
            self.assertEqual(body['model'],NAME)
            photo,query = body['messages'][-1]['content']
            self.assertEqual(photo['type'],'image_url')
            self.assertEqual(query['text'],'Что открыто?')
            decoded = QImage.fromData(base64.b64decode(photo['image_url']['url'].split(',')[1]))
            self.assertEqual(decoded.width(),1024)
            self.assertEqual(decoded.pixelColor(0,0).name(),'#aa7733')
            return httpx.Response(200,json={'choices':[{'finish_reason':'stop','message':{'content':'Ответ'}}]})

        with httpx.Client(transport=httpx.MockTransport(receive),base_url='http://localhost') as client:
            self.assertEqual(describe(client,data,'Что открыто?'),'Ответ')
            with self.assertRaises(ValueError):
                describe(client,'','Что открыто?')

    def test_ocr_without_vision(self):
        from threading import Event
        from PySide6.QtGui import QImage
        frame = QImage(200,100,QImage.Format_RGB32)
        frame.fill(0xffffffff)
        for x in range(100):
            frame.setPixel(x,3,0xff000000)
        host = Mock(vision=None)
        from luna.screen_detail import png
        host.screen.collect.return_value=[png(frame)]
        host.screen.stop_event=Event()
        with patch('luna.vision.prepare',side_effect=AssertionError), patch('luna.screen_detail.read_text',return_value='abc'):
            self.assertEqual(inspect_screen(host,'Прочитай текст на экране',Mock(),lambda:False),'abc')

    def test_denied(self):
        host = Mock(vision=None,access=None)
        host.approve.return_value = False
        with patch('luna.vision.verify'), patch('luna.vision.capture') as capture:
            with self.assertRaisesRegex(ValueError,'отменён'):
                inspect_screen(host,'Экран',Mock(),lambda:False)
            capture.assert_not_called()

    def test_missing_weights(self):
        host = Mock(vision=None,access=None)
        with patch('luna.vision.WEIGHTS',[(Path('missing.gguf'),'')]),patch('luna.vision.capture') as capture:
            with self.assertRaises(ValueError):
                inspect_screen(host,'Экран',Mock(),lambda:False)
            capture.assert_not_called()
            host.approve.assert_not_called()

    def test_missing_vision_support(self):
        with patch('luna.vision.verify'),patch('luna.vision.capture',return_value='image'), \
                patch('luna.engine.Engine') as engine,patch('luna.vision.describe') as describe_image:
            server = engine.return_value
            client = server.client.return_value.__enter__.return_value
            client.get.return_value.raise_for_status.return_value.json.return_value = {}
            with self.assertRaisesRegex(ValueError,'не подтвердил'):
                inspect_screen(Mock(vision=None,access=None),'Окно',Mock(),lambda:False)
            describe_image.assert_not_called()
            server.close.assert_called_once()
