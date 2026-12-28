import unittest
from unittest.mock import Mock,patch
from luna.prefix_lab import prepare,public_ids

class Prefix(unittest.TestCase):
    def test_waiting_or_private_slot(self):
        e=Mock(last_ids=[1])
        self.assertEqual(prepare(e,'C',lambda:True)['state'],'skipped')
        self.assertEqual(prepare(e,'C',lambda:False)['state'],'skipped')
    def test_special_tokens(self):
        c=Mock()
        tokens=iter([[30,7,9,i] for i in range(5)])
        def post(path,json):
            r=Mock()
            if path=='/tokenize':
                self.assertEqual((json['parse_special'],json['add_special']),(True,False))
                data={'tokens':next(tokens)}
            else:
                self.assertEqual(len(json['messages']),2)
                data={'prompt':'public'}
            r.raise_for_status.return_value.json.return_value=data
            return r
        c.post.side_effect=post
        self.assertEqual(public_ids(c)[0],[30,7,9])
    def test_ignore_unverified(self):
        self.assertEqual(prepare(Mock(last_ids=[],proof={'confirmed':False}),'B',lambda:False)['state'],'skipped')
