from concurrent.futures import ThreadPoolExecutor
from dieshi_trial import Store
from dieshi_trial.activity import ActivityPort
from dieshi_trial.continuity import challenge, _journal_trials
from dieshi_trial.journal import Journal, demo
from tests.test_rc24 import Pilot


class Growth(Pilot):
    def setUp(self):
        super().setUp()
        self.p=ActivityPort(self.db,'writer',quiet=(0,0))
        self.j=Journal(self.p,enabled=True)
        self.event('first')
        self.p.reflect('first','第一局很开心',model='one',source='self',stage='tentative')

    def event(self,key,topic='table',peer=''):
        self.p.plan(key,topic,action='message' if peer else 'visit',peer=peer)
        self.assertEqual(self.p.attempt(key,permitted=True),'reserved')
        self.p.outcome(key,'confirmed',receipt='secret-'+key)

    def write(self,**changes):
        args=dict(topic='table',note='可能喜欢对抗',model='one',stage='tentative',
                  source='self',evidence=[('first',1)],question='要试一下合作吗？')
        return self.j.record(**dict(args,**changes))

    def reopen(self):
        return Journal(ActivityPort(Store(self.root),'writer'),enabled=True)

    def test_explicit_opt_in(self):
        self.assertRaises(ValueError,Journal,self.p)
        self.assertRaises(ValueError,Journal,self.p,enabled=1)
        self.assertRaises(ValueError,ActivityPort,Store(self.root),'other')
        self.assertRaises(ValueError,self.write,evidence=[])
        self.assertRaises(ValueError,self.write,stage='permanent')
        self.assertRaises(ValueError,self.write,evidence=[('first',1),('first',1)])

    def test_unconfirmed(self):
        self.p.plan('unseen','table',action='read')
        def denied():
            self.assertRaises(ValueError,self.write,evidence=[('unseen',0)])
        denied()
        self.p.attempt('unseen',permitted=True)
        denied()
        self.p.outcome('unseen','unknown')
        denied()
        self.p.outcome('unseen','failed',receipt='no')
        denied()
        self.assertEqual(self.j.history('table'),[])

    def test_revise_after_reopen(self):
        self.write()
        self.event('second')
        self.j=self.reopen()
        self.write(note='一起解题也有意思',previous=1,model='two',source='mixed',
                   reason='又玩了合作类游戏',evidence=[('first',1),('second',0)])
        r=self.reopen().snapshot('table')
        self.assertEqual(len(r['confirmed_actions']),2)
        self.assertEqual(r['view']['rev'],2)
        self.assertEqual(r['view']['source'],'mixed')
        self.assertEqual(r['view']['model'],'two')
        self.assertEqual(r['open_question'],'要试一下合作吗？')
        self.assertNotIn('secret-',str(r))
        self.assertNotIn('可能喜欢对抗',str(r))
        self.assertFalse(self.db.recall('一起解题').get('facts'))
        self.assertEqual(self.db.recall('一起解题')['state'],'miss')
        self.assertEqual(self.j.history('table')[1]['note'],'可能喜欢对抗')

    def test_two_writers(self):
        self.write()
        def update(model):
            try:
                return self.reopen().record('table','再想想',model=model,previous=1,source='mixed',
                        stage='unresolved',reason='出现新情况',evidence=[('first',1)])
            except ValueError:
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(update,['one','two'])),[0,2])
        self.assertEqual(len(self.j.history('table')),2)

    def test_stale_and_withdrawal(self):
        self.write()
        self.p.reflect('first','这次记错了',model='two',source='unsure',stage='withdrawn',
                       previous=1,reason='需要复核')
        r=self.reopen().snapshot('table')
        self.assertEqual(r['decision'],'abstain')
        self.assertNotIn('开心',str(r))
        self.assertNotIn('对抗',str(r))
        self.assertRaises(ValueError,self.write,previous=1,reason='旧依据')
        self.assertRaises(ValueError,self.write,previous=1,reason='撤回依据',evidence=[('first',2)])

    def test_budget_and_clear(self):
        self.write()
        slot=self.j.handoff('table')
        self.assertEqual(slot['action'],'replace')
        self.assertEqual(self.reopen().handoff('table',visible=slot['block'])['action'],'keep')
        small=self.j.handoff('table',limit=20)
        self.assertTrue(small['limited'])
        self.assertEqual(small['block'],'')
        self.j.withdraw('table',previous=1,model='two',reason='搁置')
        self.assertEqual(self.reopen().handoff('table',visible=slot['block'])['action'],'clear')
        self.assertEqual(self.j.history('table')[0]['stage'],'withdrawn')

    def test_scope(self):
        self.assertRaises(ValueError,self.write,topic='garden')
        self.assertRaises(ValueError,self.write,peer='room')
        self.event('sent',peer='room')
        self.write(peer='room',evidence=[('sent',0)])
        self.assertEqual(self.j.snapshot('table',peer='other')['state'],'skip')
        self.assertEqual(self.j.snapshot('table')['state'],'skip')
        self.p.record_use('mute1','room','table','mute')
        self.assertEqual(self.j.snapshot('table',peer='room')['reason'],'muted')

    def test_demo(self):
        r=demo()
        self.assertEqual(r['model_calls'],0)
        self.assertEqual(r['after_withdrawal'],'clear')

    def test_protocol(self):
        tasks=challenge(journal=True)
        self.assertEqual(len(tasks),18)
        self.assertEqual(tasks,challenge(journal=True))
        self.assertEqual(sum(not t['prior'] for t in tasks),6)
        self.assertNotIn('receipt0',str(tasks))
        self.assertNotIn('expected',str(tasks))
        key=[next(k for k,v in p['choices'].items() if v==answer)
             for _,p,answer in _journal_trials(30)]
        r=challenge(dict(a=key,b=key),journal=True)
        self.assertEqual(r['pairs'][0]['both_correct'],18)
        self.assertEqual(r['scores']['a']['correct_revision_pairs'],6)
