import tempfile,unittest
from pathlib import Path
from dieshi_trial.store import Store,initialize
from dieshi_trial.phrases import score,validate_set
from dieshi_trial.practice import report,prepare,DECK,CASES,try_phrase
from dieshi_trial.rpc import tools,call

class Practice(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.db=initialize(self.root/'private')
        self.ids=prepare(self.db)
        self.q=CASES[0][0]
        self.get=self.db.recall
        self.change=self.db.manage

    def enable(self):
        for k in self.ids:self.change('approve',k,1)

    def test_confirm_then_restart(self):
        self.assertEqual(self.get(self.q)['state'],'miss')
        self.enable()
        r=Store(self.db.home).recall(self.q)
        self.assertEqual((r['decision'],r['facts']),('reference_only',[]))
        row=r['references'][0]
        self.assertEqual((row['id'],row['example_set'],row['example_rev']),(1,self.ids[0],2))
        self.assertNotIn('讨厌',str(r))

    def test_approval_scope(self):
        args=dict(id=1,rev=2,positive='路线得自己选|想自己决定路线',negative='买一张地图')
        for write in (False,True):
            t=tools(self.db,write)
            self.assertNotIn('approve',[x['name'] for x in t])
            if write:self.assertEqual(call(self.db,t,'paraphrase',args)['status'],'pending')
            else:
                with self.assertRaises(ValueError):call(self.db,t,'paraphrase',args)

    def test_work(self):
        db=initialize(self.root/'work','work')
        db.add('工作安排','工作')
        db.manage('approve',1,1)
        self.assertNotIn('paraphrase',[t['name'] for t in tools(db,True)])
        with self.assertRaises(ValueError):db.paraphrase(1,2,*DECK[0][2:])

    def test_validation(self):
        for p,n in [('重复写法','另一写法'),('相似短语|相似短语。','无关内容'),('图书借阅|如何还书','图书借阅！'),
                    ('图书借阅|如何还书','密码登记'),('我是例子|如何还书',''),('明天见|后天见','我说「再见」'),
                    ('哪里见|啥时候见','a'*60),('买票吗|取得车票','|去旅行')]:
            with self.subTest(p=p,n=n), self.assertRaises(ValueError):validate_set(p,n)

    def test_dupe(self):
        for status in ('pending','active','paused'):
            x=self.db.paraphrase(1,2,*DECK[0][2:])
            self.assertEqual((x['id'],x['status']),(self.ids[0],status))
            if status=='pending':self.enable()
            if status=='active':self.change('pause',x['id'],2)

    def test_revision(self):
        self.change('correct',1,2,'现在可以让领队选。')
        with self.assertRaises(ValueError):self.change('approve',self.ids[0],1)
        with self.assertRaises(ValueError):self.db.paraphrase(1,2,*DECK[0][2:])
        self.assertEqual(self.db.cards()[4]['status'],'stale')

    def test_withdraw(self):
        self.enable()
        self.change('remove',1,2)
        self.assertNotIn(self.ids[0],[r['id'] for r in self.db.cards()])
        self.assertFalse(self.get(self.q).get('references'))

    def test_pause_resume(self):
        self.enable()
        self.change('pause',self.ids[0],2)
        self.assertFalse(self.get(self.q).get('references'))
        self.change('resume',self.ids[0],3)
        self.assertEqual(self.get(self.q)['references'][0]['example_rev'],4)
        self.change('correct',1,2,'新的立场')
        self.assertFalse(self.get(self.q).get('references'))

    def test_no_secondary(self):
        self.enable()
        k=self.ids[0]
        with self.assertRaises(ValueError):self.db.link(1,2,k,2)
        with self.assertRaises(ValueError):self.db.teach(k,2,'新描述',True)
        with self.assertRaises(ValueError):self.db.paraphrase(k,2,*DECK[0][2:])
        self.assertEqual(self.get('内部例句')['state'],'miss')
        self.assertEqual(self.get(self.q,literal=True)['state'],'miss')

    def test_day(self):
        k=self.db.add('实验记录','额外测试',on_day='2030-07-02')['id']
        self.change('approve',k,1)
        x=self.db.paraphrase(k,2,*DECK[1][2:])['id']
        self.change('approve',x,1)
        q=CASES[4][0]
        self.assertEqual(self.get(q,ref='2030-07-02')['references'][0]['id'],k)
        self.assertFalse(self.get(q,ref='2030-07-01').get('references'))

    def test_mixed(self):
        self.enable()
        for q in (CASES[11][0],'沿线找：排练厅大门怎么关'):
            self.assertEqual(self.get(q)['state'],'weak')
            self.assertNotIn('推到底',str(self.get(q)))

    def test_guard(self):
        self.enable()
        for q in ['我为什么不讨厌被安排了','请你帮我安排一下','我为什么反感被人替我做主，别记','我为什么反感被人替我做主，正式回答','她说我为什么反感被人替我做主','我为什么反感被人替我做主，昨天呢','沿线找：机械式文字录入装置的密码']:
            self.assertFalse(self.get(q).get('references'),q)

    def test_alias_veto(self):
        self.enable()
        self.db.teach(1,2,self.q,False)
        self.assertEqual(self.get(self.q)['state'],'skip')

    def test_tag_cannot_bypass(self):
        self.change('correct',1,2,DECK[0][0],'安排')
        k=self.db.paraphrase(1,3,*DECK[0][2:])['id']
        self.change('approve',k,1)
        for q in (CASES[1][0],CASES[2][0]):
            self.assertNotIn(DECK[0][0],str(self.get(q)))
        self.assertIn(DECK[0][0],str(self.get('上次安排')))

    def test_unrelated_tag_kept(self):
        self.enable()
        k=self.db.add('登记用车单','行程')['id']
        self.change('approve',k,1)
        r=self.get(CASES[1][0])
        self.assertEqual([x['id'] for x in r['facts']],[k])

    def test_tied(self):
        self.enable()
        k=self.db.paraphrase(3,2,*DECK[0][2:])['id']
        self.change('approve',k,1)
        self.assertEqual(self.get(self.q)['state'],'weak')

    def test_other_set_negative(self):
        self.enable()
        k=self.db.paraphrase(1,2,'帮我整理路线|路线草案给我看',self.q)['id']
        self.change('approve',k,1)
        self.assertEqual(self.get(self.q)['state'],'weak')

    def test_replay(self):
        r=report()
        self.assertEqual((r['field'],r['lifecycle']),([0,18],[0,1,0]))
        self.assertEqual(r['after'],dict(right=6,wrong=0,passed=7,missed=2))
        self.assertEqual(r['retest']['right'],8)
        self.assertTrue(all(row['want']==row['extra'] for row in r['rows']))

    def test_try(self):
        r=try_phrase('换句话找：用色带印字的键盘是什么')
        self.assertEqual(r['after']['references'][0]['id'],2)
        self.assertFalse(r['before'].get('references'))

    def test_score(self):
        self.assertEqual(score(' hello! ','HELLO'),1000)
        self.assertEqual(score('几个字','几个词'),0)
