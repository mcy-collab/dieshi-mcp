from tests.test_rc24 import Pilot
from dieshi_trial import MemoryPort, Store
from dieshi_trial.activity import ActivityPort
from dieshi_trial.runtime import Runtime
from concurrent.futures import ThreadPoolExecutor


class Host(Pilot):
    def setUp(self):
        super().setUp()
        self.p=MemoryPort(self.db,'s','test',metrics=True,receipts=True,capture=True)
        self.r=Runtime(self.p)

    def ask(self,text,**kw):
        return self.r.request([dict(role='user',content=text)],**dict(self.p.binding,event='one')|kw)

    def test_gate(self):
        for params in [dict(session_id='other'),dict(other='sufficient'),dict(other='conflict')]:
            self.assertFalse(self.ask('记住纸船在房间',**params)['block'])
        self.assertEqual(self.ask('不查纸船')['route'],'skip')
        self.assertEqual(self.ask('晚上好')['route'],'idle')
        self.assertEqual(self.db.cards(),[])
        self.assertEqual(self.r.request([dict(role='assistant',content='记住纸船')],event='x',
                                      **self.p.binding)['route'],'role')

    def test_pending_once(self):
        with ThreadPoolExecutor(2) as pool:
            results=list(pool.map(self.ask,['记住纸船放在桌上']*2))
        self.assertEqual(sorted(r['route'] for r in results),['duplicate','turn'])
        self.assertEqual([r['status'] for r in self.db.cards()],['pending'])
        other=Runtime(MemoryPort(Store(self.root),'s','test'))
        self.assertEqual(other.request([dict(role='user',content='还记得吗')],event='one',
                                       **self.p.binding)['route'],'duplicate')

    def test_receipt_and_lookup(self):
        self.card('车票在书中','车票')
        self.assertIn('在书中',self.ask('车票放哪了？')['block'])
        args=dict(self.p.binding,input_tokens=80,output_tokens=10,cached_tokens=20)
        self.assertIsNone(self.r.finish(event='missing',**args))
        for _ in range(2):
            self.r.finish(event='one',**args)
        r=self.r.report()
        self.assertEqual(r['host_usage']['inputs'],80)
        self.assertEqual(r['cache_fraction'],.25)
        self.assertNotIn('车票',str(r))

    def test_capture_only(self):
        self.assertEqual(self.ask('记住纸船放在桌上',need=False)['route'],'capture')
        self.assertEqual(self.db.cards()[0]['status'],'pending')

    def activity(self):
        k=self.db.add('一起折过纸船','纸船',kind='owner',who='us')['id']
        self.db.manage('approve',k,1)
        a=ActivityPort(self.db,'agent',quiet=(0,0),cues={('room','boat'):(k,2,('下雨',))})
        return Runtime(self.p,a)

    def test_permission_and_receipt(self):
        r=self.activity()
        calls=[]
        def send(peer,event,cue):
            calls.append(event)
            return 'confirmed','receipt1'
        flags=iter([True,False])
        self.assertEqual(r.tick('x','room','下雨了',permitted=lambda _:next(flags),deliver=send),'denied')
        for _ in range(2):
            r.tick('y','room','下雨了',permitted=lambda _:True,deliver=send)
        self.assertEqual(calls,['y'])
        self.assertEqual(r.activity.usage('room','boat')['mentioned'],1)

    def test_unknown(self):
        r=self.activity()
        def send(*args):
            raise TimeoutError
        self.assertEqual(r.tick('x','room','下雨了',permitted=lambda _:True,deliver=send),'unknown')
        self.assertEqual(r.activity.wake('boat',peer='room')['unresolved']['event'],'x')
