import os,tempfile,unittest,time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from dieshi_trial.port import session_key
from dieshi_trial import register,situations,tutor,desk
from dieshi_trial.store import initialize,Store

Q='我搭船喜欢朝哪里按快门？'
GOOD='我平常搭船喜欢在哪儿按快门？'
BAD='我搭船时喜欢看书吗？'

class Gap(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=initialize(Path(tmp.name)/'test')
        self.key=self.prepare()
        self.draft=tutor.suggest(self.db,Q)

    def prepare(self,h='usual',date=''):
        k=self.db.add('我喜欢在船尾拍浪花。','临时手记',kind='owner')['id']
        situations.bind(self.db,k,1,h,'坐船','拍照','器材',date)
        self.db.manage('approve',k,2)
        return k

    def test_propose_private_only(self):
        self.assertEqual(self.draft,dict(scene=['搭船'],focus=['按快门'],id=1,rev=3,horizon='usual'))
        a=desk.act(self.db,dict(op='ask',q=Q,limit=1200))['result']
        self.assertEqual(a['draft'],self.draft)
        self.assertFalse(a['packet']['block'])
        self.assertNotIn('draft',a['answer'])
        self.assertIsNone(tutor.suggest(initialize(self.db.home.parent/'w','work'),Q))
        self.db.bind_local(lambda s:None)
        self.assertIsNone(tutor.suggest(self.db,Q))
        self.assertRaises(ValueError,tutor.examine,self.db,self.draft,Q,GOOD,BAD,True)

    def test_rollback_then_apply(self):
        before=self.db.cards(),self.db.history()
        a=tutor.examine(self.db,self.draft,Q,GOOD,BAD)
        self.assertTrue(a['passed'])
        self.assertFalse(a['applied'])
        self.assertEqual(before,(self.db.cards(),self.db.history()))
        self.assertEqual(self.db.recall(Q)['state'],'miss')
        a=tutor.examine(self.db,self.draft,Q,GOOD,BAD,True)
        self.assertTrue(a['applied'])
        d=Store(self.db.home)
        for s in (Q,GOOD,'我平时搭船时拍照呢？','我坐船在哪里拍照？'):
            r=d.recall(s)
            self.assertEqual(r['references'][0]['id'],self.key)
            self.assertEqual(r['decision'],'reference_only')
        for s in (BAD,'我上次搭船按快门呢？','我搭船按快门用什么器材？'):
            self.assertFalse(d.recall(s).get('references'))
        self.assertRaises(ValueError,tutor.examine,d,self.draft,Q,GOOD,BAD,True)
        d.manage('pause',self.key,a['rev'])
        self.assertFalse(d.recall(Q).get('references'))
        d.manage('remove',self.key,a['rev']+1)
        with d.tx() as c:self.assertFalse(c.execute('SELECT * FROM context_terms').fetchall())

    def test_collision_aborts(self):
        base=self.db.cards()
        x=tutor.examine(self.db,self.draft,Q,GOOD,'我搭船经常按快门吗？',True)
        self.assertFalse(x['applied'])
        self.assertEqual(self.db.cards(),base)
        for good,bad in [(Q,BAD),(GOOD,'你吃饭吗？'),(GOOD,'别查我搭船的事。'),('我通常坐船在哪里拍照？',BAD)]:
            self.assertRaises(ValueError,tutor.examine,self.db,self.draft,Q,good,bad,True)
        self.assertEqual(self.db.cards(),base)

    def test_no_suggestions(self):
        for s in ['别查我搭船按快门的事。','她搭船怎么按快门？','坐船怎么拍照？','我搭船拍照的器材呢？',
                  '搭船时我按快门几次？','查资料：搭船按快门','我昨天搭船按快门呢？','假如我搭船按快门呢？']:
            self.assertIsNone(tutor.suggest(self.db,s),s)
        self.prepare()
        self.assertIsNone(tutor.suggest(self.db,Q))

    def test_tamper_and_stale(self):
        self.assertRaises(ValueError,tutor.examine,self.db,dict(self.draft,scene=['别的']),Q,GOOD,BAD,True)
        self.db.manage('pause',self.key,3)
        self.db.manage('resume',self.key,4)
        self.assertRaises(ValueError,tutor.examine,self.db,self.draft,Q,GOOD,BAD,True)

    def test_last_night(self):
        k=self.prepare('once','2025-12-31')
        q='昨晚我坐船怎么拍照的？'
        a=self.db.recall(q,'2026-01-01')
        self.assertEqual(a['references'][0]['id'],k)
        self.assertFalse(self.db.recall(q,'2026-01-02').get('references'))
        self.assertFalse(self.db.recall('昨晚和今天我坐船怎么拍照的？','2026-01-01').get('references'))
        self.assertEqual(tutor.suggest(self.db,'昨晚我搭船怎么按快门？','2026-01-01')['id'],k)

    def test_index_matches_scan(self):
        self.db.indexed=False
        self.assertEqual(self.draft,tutor.suggest(self.db,Q))
        self.assertTrue(tutor.examine(self.db,self.draft,Q,GOOD,BAD)['passed'])

    def test_demo(self):
        result=tutor.demo()
        self.assertEqual([[bool(x.get('references')) for x in s] for s in result['stages']],
                         [[False]*4]*2+[[True,True,False,False],[False]*4])

class Warm(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=initialize(Path(tmp.name)/'warm')
        self.k=self.db.add('闲时轻松一点。','语气',topic='tone',kind='owner')['id']
        self.db.manage('approve',self.k,1)
        self.ask=self.bind()
        self.busy()

    def bind(self,s='one',limit=1200):
        hooks={}
        class Host:
            dieshi_ephemeral_context=True
            def register_hook(self,n,f):hooks[n]=f
        with patch.dict(os.environ,dict(DIESHI_TRIAL_HOME=str(self.db.home),DIESHI_TRIAL_SESSION=s,
                DIESHI_TRIAL_WARM='1',DIESHI_TRIAL_BYTES=str(limit)),clear=True):
            register(Host())
        return lambda q='陪我聊聊吧':bool('闲时轻松一点' in str(hooks['pre_llm_call'](
            user_message=q,session_id=s,platform='cli')))

    def busy(self,s='one'):
        for i in range(5):self.db.event(session_key('cli',s),str(i))

    def test_budget_and_cooldown(self):
        self.assertFalse(self.bind(limit=5)())
        self.assertTrue(self.ask())
        self.assertFalse(self.ask())
        self.assertFalse(self.bind()())
        self.busy('other')
        self.assertTrue(self.bind('other')())

    def test_quiet(self):
        self.assertFalse(self.ask('先别撒娇，我现在要专注'))
        self.assertFalse(self.ask())
        with patch('time.time',return_value=time.time()+902):
            self.assertFalse(self.ask())
            self.busy()
            self.assertTrue(self.ask())

    def test_formal_and_feedback(self):
        self.assertFalse(self.ask('先给正式汇报'))
        self.assertTrue(self.ask())
        self.db.feedback(self.k,2,False,'太频繁')
        self.busy('other')
        self.assertFalse(self.bind('other')())

    def test_one_concurrent_emission(self):
        with ThreadPoolExecutor(5) as pool:
            self.assertEqual(sum(pool.map(lambda _:self.ask(),range(5))),1)

    def test_stale_delivery(self):
        self.db.manage('pause',self.k,2)
        self.assertFalse(self.db.tone_window(session_key('cli','one'),expected='闲时轻松一点。'))
        self.assertRaises(ValueError,self.db.event,'some','!tone')
