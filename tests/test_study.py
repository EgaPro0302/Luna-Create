from unittest import TestCase
from luna.study import choose,REQUEST

class Study(TestCase):
    def test_select(self):
        self.assertEqual(choose('5) 1 + 8\n6) 10 - 4 =','6'),'10 - 4')
        self.assertFalse(choose('5) 1 + 8\n6) 10 - 4 =',None))
        self.assertFalse(choose('6) 7 + 2\n6) 5 - 2','6'))
        self.assertFalse(choose('16) 2 + 3','6'))
        self.assertFalse(REQUEST.fullmatch('не реши пример'))
