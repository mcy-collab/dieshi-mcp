import os,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from dieshi_trial.store import initialize
from dieshi_trial.studio import QUESTION as Q, seed_studio, studio
from dieshi_trial import register

class Weave(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=initialize(self.root/'private')
        seed_studio(self.db)
        self.ask=self.db.recall

    def add(self,text,tags,**kwargs):
        c=self.db.add(text,tags,**kwargs)
        self.db.manage('approve',c['id'],1)
        return c['id']

    def test_expansion(self):
        self.assertEqual(self.ask(Q,literal=True)['state'],'miss')
        r=self.ask(Q)
        self.assertEqual(r['state'],'related')
        self.assertEqual({x['id'] for x in r['references']},{1,2,3,4})
        self.assertEqual(r['groups'][2]['sources'],[3])
        self.assertFalse(r['facts'])
        self.assertNotIn('answer',r)

    def test_variants(self):
        for q in ['我怎么看亲密和独处？','回顾我对自由与爱情的观点','能帮我分析关心跟边界吗？']:
            self.assertEqual(self.ask(q)['state'],'related')
    def test_noise(self):
        for q in ['帮我写诗谈谈爱与自由','我在整理自由落体','梳理昨天我的爱与自由','梳理爱与自由的定义','我的电影谈谈爱与自由','我的额度重置时间和爱与自由的关系','帮我整理自由行程','介绍爱与自由的关系']:
            self.assertNotIn('references',self.ask(q))
    def test_skip(self):
        self.assertEqual(self.ask('不要分析'+Q)['state'],'skip')
        self.db.teach(1,2,Q,False)
        self.assertEqual(self.ask(Q)['state'],'skip')
    def test_alias(self):
        self.db.teach(2,2,Q,True)
        r=self.ask(Q)
        self.assertNotIn('references',r)
        self.assertEqual(r['facts'][0]['id'],2)
    def test_partial(self):
        for k in (1,4):self.db.manage('pause',k,2)
        r=self.ask(Q)
        self.assertEqual(r['state'],'partial')
        self.assertEqual(r['missing'],['关心与陪伴'])
    def test_invalid_material(self):
        self.db.add('还没提交','主动联系')
        self.add('未来某天','关心',on_day='2099-01-01')
        self.add('测试语气','关心',topic='tone')
        self.add('这是个联合条件','自由+爱情')
        self.add('转录材料','自主',kind='report')
        self.assertEqual(len(self.ask(Q,'2026-01-01')['references']),4)
    def test_revised(self):
        self.db.manage('correct',1,2,'我调整了日期','日历')
        self.assertNotIn('夜班',str(self.ask(Q)))
    def test_conflict(self):
        self.add('与旧记录有分歧','晚归，报平安')
        r=self.ask(Q)
        self.assertEqual(r['state'],'conflict')
        self.assertNotIn('夜班',str(r))
    def test_limit_balanced(self):
        for n in range(10):self.add('海边第%d次'%n,'关心，例子%d'%n)
        r=self.ask(Q)
        self.assertTrue(r['truncated'])
        self.assertEqual(len(r['references']),5)
        self.assertTrue(all(g['sources'] for g in r['groups']))
    def test_same_note(self):
        self.add('路线可以一起研究，去哪儿由我自己定。','独处')
        self.assertEqual(len(self.ask(Q)['references']),4)
    def test_one_note_two_roles(self):
        self.add('每周听音乐','清晨，习惯')
        r=self.ask('串联：清晨+习惯')
        self.assertEqual(r['state'],'partial')
        self.assertEqual(len(r['references']),1)
    def test_work(self):
        db=initialize(self.root/'work','work')
        seed_studio(db)
        self.assertNotIn('references',db.recall(Q))
        r=db.recall('串联：写作+出行')
        self.assertEqual(r['state'],'related')
        for field in ('groups','follow_up','missing'):self.assertNotIn(field,r)
        for ref in r['references']:self.assertEqual(set(ref),{'note','on_day','kind'})
    def test_preview(self):
        cases=studio(True)['cases']
        self.assertEqual(len(cases),16)
        for key,row in cases.items():
            n=int(key)
            self.assertEqual({r['id'] for r in row.get('references',[])},{i+1 for i in range(4) if n&(1<<i)})
            self.assertEqual(row['state'],('miss' if n==0 else 'related' if n&9 and n&6 else 'partial'))
    def test_hermes_mock(self):
        class Host:
            dieshi_ephemeral_context=True
            hooks={}
            def register_hook(self,k,v):self.hooks[k]=v
        h=Host()
        with patch.dict(os.environ,dict(DIESHI_TRIAL_HOME=str(self.db.home),DIESHI_TRIAL_SESSION='one'),clear=True):register(h)
        call=h.hooks['pre_llm_call']
        self.assertIsNone(call(session_id='two',platform='cli',user_message=Q))
        self.assertIn('reference_only',call(session_id='one',platform='cli',user_message=Q)['context'])
    def test_no_writeback(self):
        before=(self.db.history(),self.db.cards())
        self.ask(Q)
        self.assertEqual(before,(self.db.history(),self.db.cards()))
