"""Feed bytes to the real owner handlers without binding a TCP socket."""
import io
import json
import sys
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.test_rc24 import Pilot
from dieshi_trial.desk import server


class Stream:
    def __init__(self, data):
        self.input = io.BytesIO(data)
        self.output = io.BytesIO()

    def makefile(self, *args):
        return self.input

    def sendall(self, data):
        self.output.write(data)

    def settimeout(self, seconds):
        pass


class Handler(Pilot):
    def exercise(self, pocket):
        def fake_server(http, address, handler):
            self.assertEqual(address, ('127.0.0.1',0))
            http.server_port = 8412
            http.RequestHandlerClass = handler

        with patch.object(ThreadingHTTPServer, '__init__', fake_server):
            http, url = server(self.db,pocket=pocket)
        host = '127.0.0.1:8412'
        key = url.split('#')[-1]

        def send(origin, nonce):
            body = json.dumps(dict(op='cards' if pocket else 'list'))
            data = (f'POST /owner HTTP/1.1\r\nHost: {host}\r\nOrigin: {origin}\r\n'
                    f'X-Desk: {nonce}\r\nContent-Type: application/json\r\n'
                    f'Content-Length: {len(body)}\r\n\r\n{body}')
            socket = Stream(data.encode())
            http.RequestHandlerClass(socket, ('127.0.0.1',0), http)
            return int(socket.output.getvalue().split()[1])

        self.assertEqual(send('http://'+host,key),200)
        self.assertEqual(send('http://wrong.local',key),403)
        self.assertEqual(send('http://'+host,''),403)

    def test_owner(self):
        self.exercise(False)

    def test_pocket(self):
        self.exercise(True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
