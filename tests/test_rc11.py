import tempfile,unittest,random
from pathlib import Path
from dieshi_trial import scenes,practice,rehearsal,scale,postings
from dieshi_trial.store import initialize

Q=scenes.OBJECTS[0][-1][0]

class Pieces(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d=d=initialize(Path(td.name)/'test')
        for k in practice.prepare(d):d.manage('approve',k,1)
        self.child=d.paraphrase(2,2,rehearsal.POS,rehearsal.NEG)['id']

    def compare(self,q=Q,**kwargs):
        self.d.indexed=False
        full=self.d.recall(q,**kwargs)
        self.d.indexed=True
        self.assertEqual(full,self.d.recall(q,**kwargs),q)
        return full

    def test_trial_uses_both_sets(self):
        d=self.d
        self.assertEqual(self.compare()['state'],'miss')
        r=rehearsal.test(d,self.child,1,Q,'还记得那台装订信件的机器吗？')
        self.assertTrue(r['passed'])
        self.assertEqual(self.compare()['state'],'miss')
        d.manage('approve',self.child,1)
        out=self.compare()
        self.assertEqual(out['facts'],[])
        self.assertEqual(out['decision'],'reference_only')
        self.assertEqual(out['references'][0]['support'],[dict(id=6,rev=2),dict(id=9,rev=2)])
        self.assertEqual(self.compare(mode='classic')['state'],'miss')
        self.assertEqual(self.compare(literal=True)['state'],'miss')
        d.manage('pause',6,2)
        self.assertEqual(self.compare()['state'],'miss')
        d.manage('resume',6,3)
        self.assertEqual(self.compare()['references'][0]['support'][0]['rev'],4)
        d.manage('correct',2,2,'新的更正记录。')
        self.assertEqual(self.compare()['state'],'miss')

    def test_ambiguity(self):
        self.d.manage('approve',self.child,1)
        k=self.d.add('另一件物品。','另件商品',kind='owner')['id']
        self.d.manage('approve',k,1)
        for pos,neg in (practice.DECK[1][2:],(rehearsal.POS,rehearsal.NEG)):
            self.d.manage('approve',self.d.paraphrase(k,2,pos,neg)['id'],1)
        self.assertEqual(self.compare()['state'],'weak')
        self.d.manage('remove',k,2)
        self.assertEqual(self.compare()['references'][0]['id'],2)

    def test_repackaging_one_set_does_not_count_twice(self):
        self.d.manage('approve',self.child,1)
        self.d.manage('pause',6,2)
        pos='|'.join(reversed(rehearsal.POS.split('|')))
        k=self.d.paraphrase(2,2,pos,'洗相片的设备')['id']
        self.d.manage('approve',k,1)
        self.assertEqual(self.compare()['state'],'miss')

    def test_no_result(self):
        self.d.manage('approve',self.child,1)
        for q in ['她说'+Q,'如果'+Q,'别查，'+Q,'邻居说'+Q,'我不是说那台敲出一页信的旧家伙。',
                  '那台把信件扫描入库的机器呢？','还记得那台装订信件的机器吗？','敲门，桌上一页信呢？']:
            x=self.compare(q)
            self.assertFalse(x.get('facts') or x.get('references'),q)

    def test_hypothetical_and_shared_context(self):
        for tag,pos,more,neg,prompt,want in [
            ('下车以后','傍晚沿河堤绕路|绕到河岸等日落','从站口绕到水边看晚霞|绕远看夕阳',
             '河边夜跑|等末班车','要是我想绕远看夕阳呢？',False),
            ('毕业纪念','诗册里夹车票|火车票夹在书页间','散场后夹住票根|把票根藏进诗页',
             '车站检票|诗歌朗诵','我夹在诗册里的小票根呢？',True)]:
            k=self.d.add('物品测试记录。',tag,kind='owner')['id']
            self.d.manage('approve',k,1)
            for p in (pos,more):
                self.d.manage('approve',self.d.paraphrase(k,2,p,neg)['id'],1)
            x=self.compare(prompt)
            self.assertEqual([v['id'] for v in x.get('references',[])],[k] if want else [])
            self.assertFalse(x['facts'])

    def test_lookalikes(self):
        for tag,pos,neg,more,other,queries in [
             ('桌边工具','旋转把手削铅笔|削尖木头笔芯','铅笔画画|剪纸花边',
              '摇动手柄削出细屑|把笔削成锥形','钢笔灌墨水|打磨木板',
              ['还记得我削得很尖的木头筷子吗？']),
             ('厨房用具','螺旋钻进软木塞|拧动手柄拔出塞子','电钻钻孔|软木地板',
              '葡萄酒的瓶塞拔掉|拔酒塞的小工具','酒杯清洗|旋紧水壶盖子',
              ['酒瓶和塞子分开放呢？','那把能拔掉小钉子的工具呢？'])]:
            k=self.d.add('物品测试记录。',tag,kind='owner')['id']
            self.d.manage('approve',k,1)
            for p,n in [(pos,neg),(more,other)]:
                self.d.manage('approve',self.d.paraphrase(k,2,p,n)['id'],1)
            for q in queries:
                x=self.compare(q)
                self.assertFalse(x.get('facts') or x.get('references'),q)

    def test_replay(self):
        for i,r in enumerate(scenes.demo()):
            states=[s['state'] for s in r['stages']]
            self.assertEqual(states,['miss','partial' if i in (0,1,4,6) else 'miss','miss'])
            if states[1]=='partial':self.assertEqual(r['stages'][1]['references'][0]['id'],[1,4,7][max(0,(i-2)//2)])

class Graph(unittest.TestCase):
    def test_directed_reach(self):
        with tempfile.TemporaryDirectory() as td:
            d=initialize(Path(td)/'graph')
            scale.seed(d,180)
            rng=random.Random(306)
            with d.tx(True) as c:
                c.executemany('INSERT OR IGNORE INTO links VALUES(?,?)',[(9,10),(10,11),(11,12),(11,9),(3,9),(9,14)]
                   +[tuple(rng.sample(range(15,181),2)) for _ in range(430)])
                c.execute("UPDATE cards SET on_day='2001-09-11' WHERE id=14")
            with d.tx() as c:
                _,edges=postings.shortlist(c,'库存A00000','2030-01-03',graph=True)
                self.assertEqual(edges,[(9,10),(9,14),(10,11)])
            self.assertEqual([x['id'] for x in d.recall('库存A00000',ref='2030-01-03')['facts']],[9,10,11])
            for q in scale.QUERIES+['库存A%05d'%i for i in range(95)]+['库存A00000 库存A00009','库存A00000 库存A00150']:
                d.indexed=False
                x=d.recall(q,ref='2030-01-03')
                d.indexed=True
                self.assertEqual(d.recall(q,ref='2030-01-03'),x,q)
