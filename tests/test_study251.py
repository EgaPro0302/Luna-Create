"""Synthetic attachment and stubbed recognition. No camera, portal or model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock,patch

from PySide6.QtGui import QImage

from luna.metrics import Trace,current
from luna.study import agrees,solve


class StudyVerification(TestCase):
    def test_exact_transcription(self):
        for value in ('31+7','31 + 7 =','31 + 7 = ?','31 + 7 = 38',
                      '31+7\u00a0=','31+7\u202f=\u202f38'):
            with self.subTest(value=value):
                self.assertTrue(agrees('31+7',value))
        self.assertTrue(agrees('3×7','3 * 7 = 21'))
        self.assertTrue(agrees('3−7','3 - 7 = -4'))
        self.assertTrue(agrees('10÷5','10 / 5 = 2'))

    def test_disagreement_and_ambiguous_format(self):
        for value in ('31+7=39','31+8','31-7','30+8=38','38','3 1+7','31+7==?',
                      '31 + 7.','31+7\n38','31+7 = 38.','?','31 + 7 = 3 8',
                      '31+7 = 38\n1+2=3','31+7 = 038','31+7=37+1','?31+7',
                      '31+7 = 38\nуверен','3\u00a01+7','31+7 = 38.0','31+7=3\n8'):
            with self.subTest(value=value):
                self.assertFalse(agrees('31+7',value))
        self.assertFalse(agrees('3 1+7','31+7'))
        self.assertFalse(agrees('3**7','3* *7'))
        self.assertFalse(agrees('1/0','1/0 = 0'))

    def test_attachment_uses_calculator_only_after_agreement(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'fixture.png'
            image=QImage(160,70,QImage.Format_RGB32)
            image.fill('white')
            self.assertTrue(image.save(str(path),'PNG'))
            ocr=('block_num\tpar_num\tline_num\tleft\ttop\twidth\theight\tconf\ttext\n'
                 '1\t1\t1\t10\t15\t100\t20\t91\t31+7=\n')
            for candidate,good in [('31 + 7 = 38',True),('31 + 7 = 39',False),('38',False)]:
                trace=Trace()
                with self.subTest(candidate=candidate),current.set(trace), \
                        patch('luna.pdf_reader.run',return_value=ocr),patch('luna.vision.prepare'), \
                        patch('luna.vision.VisionEngine.respond',return_value=candidate) as vlm:
                    result=solve(Mock(),[path],'Реши пример на фото',lambda:False,Mock())
                    vlm.assert_called_once()
                    self.assertTrue(vlm.call_args.kwargs['attachment'])
                    self.assertNotIn('31+7',vlm.call_args.args[1])
                    self.assertEqual('local_arithmetic' in [name for name,_,_ in trace.intervals],good)
                    if good:
                        self.assertEqual(result,'31+7 = 38')
                        self.assertEqual(trace.route,'attachment_ocr_vlm_arithmetic')
                    else:
                        self.assertIn('Проверь числа и знаки',result)
