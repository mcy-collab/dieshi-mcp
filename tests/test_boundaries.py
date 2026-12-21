import io,tempfile,unittest,os,json
from pathlib import Path
from unittest.mock import patch
from dieshi_trial import desk,changes,folio
from dieshi_trial.store import initialize,Store
from dieshi_trial.gateway import Gateway,create_app,introspector
from dieshi_trial.companion import Companion

class Boundary(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name).resolve()
    def test_legacy_owner_in_memory(self):
        # Exercise the actual legacy handler with raw HTTP bytes, not a TCP listener.
        db=initialize(self.path/'demo')
        class Stream:
            def __init__(self,raw):self.raw,self.response=raw,b''
            def settimeout(self,timeout):pass
            def makefile(self,*a,**kw):return io.BytesIO(self.raw)
            def sendall(self,buf):self.response+=bytes(buf)
        with patch('http.server.ThreadingHTTPServer.server_bind',lambda s:setattr(s,'server_port',4500)),patch('http.server.ThreadingHTTPServer.server_activate',lambda s:None):
            http,url=desk.server(db)
        with http:
            host='127.0.0.1:4500'
            key=url.split('#')[1]
            for origin,nonce,status in [(host,key,200),('other.invalid',key,403),(host,'',403)]:
                raw=('POST /owner HTTP/1.1\r\nHost: '+host+'\r\nOrigin: http://'+origin+'\r\nX-Desk: '+nonce+
                     '\r\nContent-Type: application/json\r\nContent-Length: 13\r\n\r\n{"op":"list"}').encode()
                req=Stream(raw)
                http.RequestHandlerClass(req,('127.0.0.1',1234),http)
                self.assertEqual(int(req.response.split(b' ')[1]),status)
    def test_binding(self):
        for i,db in enumerate([initialize(self.path/'d'),initialize(self.path/'w','work','offline-pilot')]):
            self.assertRaises(ValueError,changes.enable,db)
            self.assertRaises(ValueError,Companion,db,'s','cli')
            self.assertRaises(ValueError,Gateway,db,'https://demo.example/mcp','https://id.example','s',lambda t:None)
    def test_factory(self):
        a=folio.sample(self.path/'one')
        b=folio.sample(self.path/'two')
        env=dict(DIESHI_PRIVATE_PILOT=str(a.home),DIESHI_RESOURCE='https://demo.example/mcp',
                 DIESHI_ISSUER='https://id.example',DIESHI_INTROSPECTION='https://id.example/check',
                 DIESHI_SUBJECT='pilot',DIESHI_INTROSPECTION_BASIC='dGVzdA==')
        with patch.dict(os.environ,env,clear=True):
            app=create_app()
            self.assertEqual(app.db.home,a.home)
            os.environ['DIESHI_INTROSPECTION']='https://other.example/check'
            self.assertRaises(ValueError,create_app)
        ticket=folio.state(a)['tickets'][0]['ticket']
        changes.review(a,ticket,True)
        self.assertEqual(len(folio.state(Store(a.home))['tickets']),0)
        self.assertEqual(len(folio.state(b)['tickets']),1)
    def test_introspection(self):
        self.assertRaises(ValueError,introspector,'http://test.example/check','dGVzdA==')
        verify=introspector('https://test.example/check','dGVzdA==')
        with patch('http.client.HTTPSConnection') as conn:
            r=conn.return_value.getresponse.return_value
            r.status=302
            self.assertRaises(ValueError,verify,'sample')
            r.status=200
            r.headers.get_content_type.return_value='application/json'
            r.read.return_value=b'{"active":false}'
            self.assertFalse(verify('sample')['active'])
            self.assertEqual(conn.return_value.close.call_count,2)
