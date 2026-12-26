import os,random,unittest
from unittest.mock import patch
from luna.native_backend import extension,rgba_diff

class PixelDifference(unittest.TestCase):
    def test_cases(self):
        rng=random.Random(761)
        for w,h,pad in ((1,1,3),(30,17,0),(129,60,4)):
            stride=4*w+pad
            a=rng.randbytes(h*stride)
            cases=[[],[0],[w-1],[(h-1)*w],[w*h-1],range(w),range(0,w*h,w),range(0,w*h,2),
                   [i for i in range(w*h) if rng.randrange(3)],range(w*h)]
            for changed in cases:
                b=bytearray(a)
                if pad:
                    b[-1]^=255
                for index in changed:
                    b[(index//w)*stride+index%w*4+3]^=255
                xs=[i%w for i in changed]
                ys=[i//w for i in changed]
                expected=(min(xs),min(ys),max(xs)+1,max(ys)+1,len(xs)) if xs else None
                for mode in ('python','auto',os.getenv('LUNA_DIFF','python')):
                    self.assertEqual(rgba_diff(a,b,w,h,stride,mode),expected)
        if os.getenv('LUNA_DIFF')=='rust':
            self.assertEqual(extension().API,1)

    def test_invalid(self):
        for args in ((1,1,-1),(2,2,4),(0,1,4),(1,1,5),(1<<60,1,4)):
            with self.assertRaises(ValueError):
                rgba_diff(b'1234',b'1234',*args)
        with patch('luna.native_backend.extension',return_value=None):
            self.assertIsNone(rgba_diff(b'abcd',b'abcd',1,1,4,'auto'))
            with self.assertRaises(RuntimeError):
                rgba_diff(b'abcd',b'abcd',1,1,4,'rust')
        with patch('luna.native_backend.extension',side_effect=AssertionError):
            self.assertIsNone(rgba_diff(b'abcd',b'abcd',1,1,4,'python'))
