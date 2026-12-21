from pathlib import Path
import tempfile,unittest
from unittest.mock import patch
from dieshi_trial import courses,transfer
from dieshi_trial.crosswalk import ready,run
from dieshi_trial.classroom import samples
from dieshi_trial.store import initialize,Store
from dieshi_trial.budget import deliver
from dieshi_trial.rpc import tools,call

class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=initialize(self.root/'here')
        self.q='如何把实验台换了原点后同一个点的位置算出，只有平移？'
        self.ask=self.db.recall
    def test_examples(self):
        cases=run()
        self.assertEqual(len(cases),9)
        for i,c in enumerate(cases):
            self.assertEqual(c['later'],'miss' if i<3 else 'partial')
            for v in c['variants']:
                self.assertTrue(v['passed'],v)
                self.assertEqual(v['prior'],'miss')
    def test_reorder_and_substitute(self):
        ready(self.db)
        import itertools
        for noun in ['机械臂','绘本','沙盘','拼图','海图','显微镜','灯光台','X光片']:
            for order in itertools.permutations(('同一个点','移动原点','只做平移')):
                q='找方法：'+noun+'，'+'，'.join(order)
                self.assertEqual(self.ask(q)['route'],'transfer')
                self.assertEqual(len(self.ask(q)['references']),2)
                for extra in ('，但会拉伸','，只有平移吗','，后来又旋转','，实际并非只平移'):
                    self.assertNotIn('references',self.ask(q+extra))
    def test_no_consent(self):
        ready(self.db)
        base='怎样给出降温提醒？对方说过不喜欢围巾'
        self.assertEqual(self.ask(base)['reason'],'missing')
        for suffix in ('，还想听别的音乐','，不欢迎其他建议','，还想听别的建议，但连提醒也谢绝了','，可能还想听别的建议','，还想听别的建议吗','，并没说还想听别的建议','，别再提醒'):
            self.assertNotIn('references',self.ask(base+suffix))
        self.assertEqual(self.ask(base+'，欢迎其他建议')['decision'],'reference_only')
    def test_controls(self):
        ready(self.db)
        self.assertNotIn('references',self.ask(self.q,literal=True))
        for mode in ('lexical','classic'):
            self.assertNotIn('references',self.ask(self.q,mode=mode))
        for fragment in ('我','昨天','别查','不要','她','口令','小说','他','上次','隐私','朋友说','别用','几点'):
            self.assertNotIn('references',self.ask('找方法：'+self.q+fragment))
        self.assertEqual(initialize(self.root/'work','work').recall('找方法：'+self.q)['state'],'skip')
        self.assertEqual(initialize(self.root/'other').recall(self.q)['state'],'miss')
    def test_scope_and_budget(self):
        ready(self.db)
        result=call(self.db,tools(self.db,False),'recall',dict(query=self.q))
        self.assertEqual(result['decision'],'reference_only')
        self.assertFalse(result['facts'])
        self.assertNotIn('24|-5',str(result))
        old=deliver(result)
        self.assertIn('原点',old['block'])
        tiny=deliver(result,10,old['block'])
        self.assertTrue(tiny['limited'])
        self.assertEqual(tiny['action'],'clear')
        self.assertNotIn('references',self.ask('练习题：'+self.q))
        self.assertEqual(self.ask('查书架：红线跨屏')['route'],'shelf')
    def test_revocation(self):
        k=ready(self.db)[0]
        self.assertEqual(Store(self.root/'here').recall(self.q)['route'],'transfer')
        self.db.manage('pause',k,2)
        self.assertNotIn('references',self.ask(self.q))
        self.db.manage('resume',k,3)
        self.assertEqual(self.ask(self.q)['route'],'transfer')
        self.db.manage('pause',1,2)
        self.db.manage('resume',1,3)
        self.assertNotIn('references',self.ask(self.q))
        self.db.manage('remove',1,4)
        with self.db.tx() as c:
            for t in ('triggers','patterns'):
                self.assertFalse(c.execute('SELECT 1 FROM '+t+' WHERE source=1').fetchone())
    def test_expiry(self):
        ready(self.db)
        with patch('dieshi_trial.store.today',return_value='2100-01-01'):
            self.assertNotIn('references',self.ask(self.q,ref='2000-01-01'))
    def test_ambiguous(self):
        ready(self.db)
        both=self.ask('找方法：'+self.q+'两侧等宽的内框宽和外框宽')
        self.assertEqual(both['state'],'conflict')
        self.assertNotIn('references',both)
    def test_unapproved(self):
        courses.enroll(self.db,samples())
        self.db.manage('approve',1,1)
        self.assertNotIn('references',self.ask(self.q))
        x=courses.submit(self.db,1,2,1,'24|-5','共同坐标相减','移动+平移','移动与平移','相册')
        self.db.assess(x['id'],1,'平移及移动','海洋')
        self.assertNotIn('references',self.ask(self.q))
    def test_slot_validation(self):
        v=samples()[0]
        for x in (None,{},dict(v['transfer'],roles={}),dict(v['transfer'],reject=['换原点']),dict(v['transfer'],reject=['.*'])):
            with self.assertRaises(ValueError):courses.enroll(self.db,[dict(v,transfer=x)])
        self.assertFalse(self.db.cards())
        self.assertEqual(len(transfer.match('用同一个点',{'a':['同一个点'],'b':['一个点']})),1)
    def test_legacy_and_owner_rule(self):
        a,b=samples()
        del a['transfer']
        b['transfer']=dict(roles={'取外侧':['包裹宽'],'取内侧':['原件宽']},requires={'均匀':['左右对称']},reject=['异形'])
        courses.enroll(self.db,[a,b])
        self.db.manage('approve',2,1)
        x=courses.submit(self.db,2,2,1,'216|297','加两份留量','测量+留量','测量留量','颜色')
        self.db.assess(x['id'],1,'留量的测量','星星')
        self.db.manage('approve',x['id'],1)
        r=self.ask('如何用原件宽求包裹宽，左右对称？')
        self.assertEqual(r['references'][0]['id'],2)
        self.assertEqual(self.ask('如何用原件宽求包裹宽，左右对称，但异形？')['reason'],'excluded')
