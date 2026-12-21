from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from unittest.mock import patch
from dieshi_trial import Store, MemoryPort
from dieshi_trial.activity import ActivityPort
from dieshi_trial.continuity import challenge, _contrast
from dieshi_trial.external import ReferenceIndex
from dieshi_trial.logic import BJ
from dieshi_trial.rpc import call, tools
from dieshi_trial.scale import seed
from tests.test_rc24 import Pilot


class Source:
    hook = None
    calls = 0

    def fetch(self, ns, key):
        self.calls += 1
        action, self.hook = self.hook, None
        if action:
            action()
        return 'v1', '车票夹在书中'


class Boundaries(Pilot):
    def source(self):
        src = Source()
        idx = ReferenceIndex(self.db, 'test', src)
        idx.stage([('one','车票'), ('two','车票')])
        idx.review(1,1,'approve')
        src.calls = 0
        return src,idx

    def test_decline_all_entries(self):
        src, _ = self.source()
        port = MemoryPort(self.db,'a','test',capture=True)
        for q in ['不查车票','车票不查了','记住不查车票','如果车票丢了','妈妈的车票在哪',
                  '车票放哪，开玩笑的','我说的不是车票']:
            self.assertEqual(port.before_reply(q,need=True)['action'],'clear')
            self.assertEqual(port.turn(q)['action'],'clear')
            self.assertEqual(call(self.db,tools(self.db,False),'recall',dict(query=q))['state'],'skip')
        self.assertEqual(src.calls,0)
        self.assertIn('夹在书中',port.lookup('车票放哪了？'))

    def test_concurrent_veto(self):
        src, _ = self.source()
        key = self.card('信封在楼下','信封')
        other = Store(self.root)
        q = '车票放哪了？'
        with ThreadPoolExecutor(max_workers=1) as pool:
            src.hook = lambda: pool.submit(other.teach,key,2,q,False).result(timeout=3)
            self.assertEqual(MemoryPort(self.db,'a','test').before_reply(q),dict(action='clear',block=''))
        self.assertEqual(self.db.recall(q)['state'],'skip')

    def test_concurrent_local(self):
        src,_ = self.source()
        src.hook = lambda: self.card('票在包里','车票')
        self.assertEqual(self.db.recall('车票')['state'],'skip')
        self.assertEqual(self.db.recall('车票')['state'],'conflict')

    def test_concurrent_external(self):
        src,idx = self.source()
        src.hook = lambda: idx.review(2,1,'approve')
        self.assertEqual(self.db.recall('车票')['state'],'skip')
        self.assertEqual(self.db.recall('车票')['state'],'conflict')

    def test_compound_preferences(self):
        note = '我喜欢下雨，也讨厌刮风。'
        self.card(note,'下雨,刮风')
        for q in (note,'我喜欢下雨','我讨厌刮风','我是不是喜欢下雨'):
            self.assertEqual(self.db.recall(q)['state'],'hit')
        self.assertEqual(self.db.recall('我喜欢刮风')['decision'],'abstain')

    @patch('dieshi_trial.activity._now', return_value=datetime(2030,1,1,12,tzinfo=BJ))
    def test_whole_label(self,clock):
        k=self.db.add('一起散步','海边',kind='owner',who='us')['id']
        self.db.manage('approve',k,1)
        p=ActivityPort(self.db,'test',cues={('room','sea'):(k,2,('海边下雨',))},
                       concepts=[['下雨','落雨'],['海边','海滨']])
        for q in ['海滨落雨了','海边下雨了']:
            self.assertEqual(p.suggest('room',q,permitted=True)['reason'],'cue')
        for q in ['海滨很晴朗','小区里落雨了']:
            self.assertEqual(p.suggest('room',q,permitted=True)['reason'],'miss')

    def test_changed_view_needs_review(self):
        self.card('我喜欢下雨','下雨')
        self.assertEqual(self.db.recall('我对下雨改观了')['decision'],'abstain')
        self.assertEqual(self.db.recall('主要是下雨')['state'],'hit')

    def test_precise_trail(self):
        seed(self.db,1800)
        q='帮我回顾一下库存A00037的事'
        fast=self.db.recall(q)
        self.db.indexed=False
        self.assertEqual(fast,self.db.recall(q))
        self.assertEqual([r['id'] for r in fast['references']],[46])

    def test_contrast_control(self):
        tasks=challenge()
        self.assertEqual(len(tasks),18)
        self.assertNotIn('expected',str(tasks))
        def overlap(p):
            def score(s):
                return sum(s[i:i+2] in p['prior'] for i in range(len(s)-1))
            return max(p['choices'],key=lambda k:score(p['choices'][k]))
        key=[next(k for k,v in p['choices'].items() if v==y) for _,p,y in _contrast(30)]
        baseline=list(map(overlap,tasks))
        r=challenge(dict(control=key,naive=baseline,copy=baseline))
        self.assertEqual(r['scores']['control']['correct'],18)
        self.assertEqual(r['scores']['control']['withdrawn'],6)
        self.assertLess(r['scores']['naive']['correct'],12)
        self.assertEqual(r['pairs'][-1]['agreement'],18)
        self.assertLess(r['pairs'][-1]['both_correct'],12)
