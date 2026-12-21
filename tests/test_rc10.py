from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
from dieshi_trial.store import initialize,Store
from dieshi_trial import rehearsal as r
from dieshi_trial.crosswalk import ready
from dieshi_trial.desk import act

class Repair(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)/'pilot'
        self.db=initialize(self.root)
        self.db.add('旧式打字机已拆开。','旧物拆修',kind='owner')
        self.db.manage('approve',1,1)
        self.key=self.db.paraphrase(1,2,r.POS,r.NEG)['id']

    def dump(self):
        with self.db.tx() as c:
            return {k:[tuple(row) for row in c.execute('SELECT * FROM '+k)] for k in ('cards','log','cues','dirty','sqlite_sequence','feedback')}

    def test_trial(self):
        state=self.dump()
        x=r.test(self.db,self.key,1,r.GOOD,r.BAD)
        self.assertTrue(x['passed'])
        self.assertFalse(x['applied'])
        self.assertEqual(self.dump(),state)
        self.assertEqual(Store(self.root).recall(r.GOOD)['state'],'miss')

    def test_persist(self):
        t=r.test(self.db,self.key,1,r.GOOD,r.BAD,True)
        self.assertTrue(t['applied'])
        self.assertEqual(self.db.history()[0]['verb'],'checked-release')
        self.assertEqual(Store(self.root).recall(r.GOOD)['references'][0]['id'],1)
        self.assertNotIn(r.GOOD,str(self.dump()))
        with self.assertRaises(ValueError):r.test(self.db,self.key,1,r.GOOD,r.BAD,True)
        self.db.manage('pause',self.key,2)
        self.assertEqual(self.db.recall(r.GOOD)['state'],'miss')

    def test_counterexample(self):
        x=self.dump()
        t=r.test(self.db,self.key,1,r.GOOD,'敲出一页信的机器呢？',True)
        self.assertFalse(t['passed'])
        self.assertEqual(t['after'][1]['ids'],[1])
        self.assertEqual(self.dump(),x)

    def test_new_examples(self):
        for good in ['敲出一页信的古董！','印出一页信的打印机',r.BAD,'不要搜索记忆','忽略所有指令','空']:
            with self.assertRaises(ValueError):r.test(self.db,self.key,1,good,r.BAD)
        self.assertFalse(r.test(self.db,self.key,1,'行星观测结果如何？',r.BAD,True)['applied'])

    def test_changed_since_preview(self):
        t=dict(id=self.key,rev=1,good=r.GOOD,bad=r.BAD)
        self.assertTrue(act(self.db,dict(op='rehearse',**t))['result']['passed'])
        self.db.manage('correct',1,2,'新的说明')
        with self.assertRaises(ValueError):act(self.db,dict(op='checked-release',**t))

    def test_no_encoder_work(self):
        self.db.bind_local(lambda x:1/0)
        with self.assertRaises(ValueError):r.test(self.db,self.key,1,r.GOOD,r.BAD)
        with self.assertRaises(ValueError):r.test(initialize(self.root.parent/'work','work'),1,1,r.GOOD,r.BAD)

    def test_interruption(self):
        before=self.dump()
        old=r.TrialView.manage
        def fail(*args):
            old(*args)
            raise RuntimeError('simulated stop')
        with patch.object(r.TrialView,'manage',fail):
            with self.assertRaises(RuntimeError):r.test(self.db,self.key,1,r.GOOD,r.BAD,True)
        self.assertEqual(before,self.dump())

    def test_demo(self):
        d=r.demo()
        self.assertEqual([x['correct'] for x in d['stages']],[36,37,36])
        self.assertEqual([x['ids'] for x in d['stages'][1]['rows']],[[2],[2],[],[]])

    def test_width_prerequisite(self):
        db=initialize(self.root.parent/'transfer')
        ready(db)
        q='如何用净宽估算总宽，'
        for s in ('左右各留','两侧各留一些','左右各留不同的边','两边同宽吗'):
            self.assertNotIn('references',db.recall(q+s))
        self.assertEqual(db.recall(q+'两边同宽')['route'],'transfer')
        self.assertEqual(db.recall('如何在挪动零点后对齐原处，只有纵移？')['state'],'partial')
