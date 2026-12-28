from pathlib import Path
import socket,threading,unittest
from unittest.mock import patch,Mock
from luna.engine import Engine,serving
from luna.local_stream import Request

class Cancel(unittest.TestCase):
    def setUp(self):
        self.e=Engine()
        self.addCleanup(self.e.close)
    def test_before_connect(self):
        with patch('httpcore.SyncBackend.connect_unix_socket') as connect:
            with self.assertRaises(InterruptedError),serving(self.e,lambda:True):pass
            connect.assert_not_called()
    def test_wait_headers(self):
        e=self.e
        got=threading.Event()
        outcome=[]
        def ask():
            try:
                with serving(e) as c:
                    c.post('/completion',json={'prompt':'test'})
            except InterruptedError:outcome.append('cancel')
        with socket.socket(socket.AF_UNIX) as server:
            server.settimeout(3)
            server.bind(e.sock)
            server.listen()
            worker=threading.Thread(target=ask)
            worker.start()
            conn,_=server.accept()
            with conn:
                conn.settimeout(3)
                self.assertIn(b'POST',conn.recv(1024))
                e.cancel_request()
                worker.join(2)
                self.assertFalse(worker.is_alive())
                self.assertEqual(outcome,['cancel'])
    def test_idle_without_assignment_is_insufficient(self):
        e=self.e
        e.slots=Mock(task=5,released=5)
        owner=Request(e,lambda:True)
        owner.sent=True
        owner.before=5
        with patch.object(e,'process'),patch.object(e,'stop') as stop,patch('time.monotonic',side_effect=[0,13]):
            owner.settle()
            stop.assert_called_once()
