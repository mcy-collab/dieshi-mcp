from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json,time,unittest
from concurrent.futures import ThreadPoolExecutor
from dieshi_trial import changes
from dieshi_trial.store import initialize
from dieshi_trial.gateway import Gateway,R,W

class Bridge(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db=initialize(Path(d.name)/'sample',owner='offline-pilot')
        changes.enable(self.db)
        self.auth=dict(iss='https://issuer.example',sub='demo',active=True,scope=R+' '+W,
                       aud='https://demo.example/mcp',exp=int(time.time())+120)
        self.app=Gateway(self.db,self.auth['aud'],self.auth['iss'],'demo',lambda t:self.auth if t=='demo' else {})
    def post(self,m='tools/list',p=None,raw=None,**kw):
        data=raw if raw is not None else json.dumps(dict(jsonrpc='2.0',id=1,method=m,params=p or {})).encode()
        e={'wsgi.input':BytesIO(data),'wsgi.url_scheme':'https','CONTENT_LENGTH':str(len(data)),
           'HTTP_HOST':'demo.example','PATH_INFO':'/mcp','REQUEST_METHOD':'POST','CONTENT_TYPE':'application/json',
           'HTTP_ACCEPT':'application/json, text/event-stream','HTTP_AUTHORIZATION':'Bearer demo'}
        e.update(kw)
        status=[]
        body=b''.join(self.app(e,lambda s,h:status.append(int(s[:3]))))
        return status[0],json.loads(body) if body else {}
    def call(self,name,**a):
        code,b=self.post('tools/call',dict(name=name,arguments=a))
        self.assertEqual(code,200)
        r=b['result']
        if r['isError']:return None
        return json.loads(r['content'][0]['text'])
    def test_handshake(self):
        self.assertEqual(self.post('initialize',dict(protocolVersion='2025-11-25'))[1]['result']['protocolVersion'],'2025-11-25')
        self.assertEqual(self.post(raw=b'{"method":"notifications/initialized","jsonrpc":"2.0"}')[0],202)
        self.assertEqual(self.post(REQUEST_METHOD='GET',PATH_INFO='/.well-known/oauth-protected-resource/mcp',HTTP_AUTHORIZATION='')[1]['resource'],self.auth['aud'])
        self.assertEqual(self.post(REQUEST_METHOD='GET')[0],405)
        self.assertEqual([t['name'] for t in self.post()[1]['result']['tools']],['recall','propose','request_revision'])
    def test_auth(self):
        for key,v in [('sub','another'),('aud','other'),('iss','other'),('active',False),('nbf',9999999999),('exp',1)]:
            old=self.auth[key] if key in self.auth else 0
            self.auth[key]=v
            self.assertEqual(self.post()[0],401)
            self.auth[key]=old
        self.auth['scope']=R
        self.assertEqual(len(self.post()[1]['result']['tools']),1)
        for n in ['request_revision','propose']:
            self.assertEqual(self.post('tools/call',dict(name=n))[0],403)
        self.auth['scope']=W
        self.assertEqual(self.post()[0],403)
    def test_transport(self):
        for opts,code in [({'HTTP_ORIGIN':'https://other.example'},403),({'HTTP_HOST':'other'},403),
           ({'HTTP_AUTHORIZATION':''},401),({'HTTP_ACCEPT':''},406),({'CONTENT_LENGTH':'65537'},400),
           ({'HTTP_MCP_PROTOCOL_VERSION':'x'},400),({'raw':b'{"x":1,"x":1}'},400),({'raw':b'[]'},400)]:
            self.assertEqual(self.post(**opts)[0],code)
    def test_forbidden(self):
        for n in ['approve','remove','list','observe','lesson','pause','manage','review']:
            self.assertIsNone(self.call(n))
        for a in [dict(owner='other'),dict(tags='密码'),dict(note='不要记住这句'),dict(note='验证码')]:
            self.assertIsNone(self.call('propose',**dict({'note':'颜色','tags':'墨水'},**a)))
        self.assertFalse(self.db.cards())
    def approved(self):
        a=dict(note='窗边放着墨水瓶。',tags='墨水瓶')
        k=self.call('propose',**a)['id']
        self.assertEqual(self.call('propose',**a)['id'],k)
        self.assertNotIn('窗边',str(self.call('recall',query='墨水瓶')))
        self.db.manage('approve',k,1)
        self.assertIn('窗边',str(self.call('recall',query='墨水瓶')))
        return dict(id=k,rev=2,note='墨水瓶在书柜里。',tags='墨水瓶')
    def test_revisions(self):
        a=self.approved()
        x=self.call('request_revision',**a)
        self.assertEqual(x,self.call('request_revision',**a))
        changes.review(self.db,x['ticket'],False)
        self.assertEqual(self.db.cards()[0]['rev'],2)
        y=self.call('request_revision',**a)
        self.assertNotIn('书柜',str(self.call('recall',query='墨水瓶')))
        changes.review(self.db,y['ticket'],True)
        self.assertIn('书柜',str(self.call('recall',query='墨水瓶')))
        self.assertIn('窗边',str(self.db.revisions(1)))
        self.assertIsNone(self.call('request_revision',**a))
    def test_stale(self):
        a=self.approved()
        ticket=self.call('request_revision',**a)['ticket']
        self.db.manage('pause',a['id'],2)
        self.assertRaises(ValueError,changes.review,self.db,ticket,True)
        self.assertEqual(self.db.cards()[0]['status'],'paused')
    def test_race(self):
        a=self.approved()
        with ThreadPoolExecutor(4) as pool:
            ids=list(pool.map(lambda _:self.call('request_revision',**a)['ticket'],range(4)))
            self.assertEqual(len(set(ids)),1)
            def attempt(i):
                try:return changes.review(self.db,i,True)['accepted']
                except ValueError:return False
            self.assertEqual(sum(pool.map(attempt,ids)),1)
    def test_approved_roundtrip(self):
        from dieshi_trial import folio
        from dieshi_trial.companion import Companion
        from dieshi_trial.store import Store
        # A deliberately shared synthetic path for the end-to-end test only.
        k=self.call('propose',note='车票夹在地图里。',tags='车票')['id']
        bot=Companion(self.db,'one','cli')
        self.assertNotIn('地图',bot.turn('车票')['block'])
        folio.owner(self.db,dict(op='approve',id=k,rev=1))
        r=self.call('recall',query='车票')['facts'][0]
        self.assertIn('地图',bot.turn('车票')['block'])
        a=self.call('request_revision',id=r['id'],rev=r['rev'],note='车票夹在画册里。',tags='车票')
        self.assertNotIn('画册',bot.turn('车票')['block'])
        reopened=Store(self.db.home)
        folio.owner(reopened,dict(op='review',ticket=a['ticket'],accept=True))
        self.assertIn('画册',bot.turn('车票')['block'])
        self.assertNotIn('地图',str(self.call('recall',query='车票')))
        folio.owner(reopened,dict(op='pause',id=k,rev=3))
        self.assertNotIn('画册',bot.turn('车票')['block'])
        self.assertNotIn('画册',str(self.call('recall',query='车票')))
