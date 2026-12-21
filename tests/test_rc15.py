import tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dieshi_trial import nearby as n, paired, situations, desk
from dieshi_trial.store import initialize

Q='我冰滴通常怎么浸泡？'
G='我冰滴会浸泡吗？'
B='我冰滴喝完去看茶叶怎么浸泡？'
EDGES=[('冰滴','磨粉'),('冷萃','磨粉'),('冷萃','浸泡')]

def train(db,k,rev,u,v):
    qs=[f'我{u}怎么{v}？',f'我一般{u}会{v}吗？',f'我{u}用什么工具？',
        f'我在外面怎么{v}？',f'我每次{u}都要{v}吗？']
    x=paired.exercise(db,k,rev,qs,sorted([u,v]))
    assert x['applied'],x
    return x['pair_id']

def card(db,edges,avoid='出差',horizon='usual'):
    k=db.add('先记录室温。','试验记录',kind='owner')['id']
    situations.bind(db,k,1,horizon,'制饮','器具',avoid,'2026-12-19' if horizon=='once' else '')
    db.manage('approve',k,2)
    for i,(u,v) in enumerate(edges):train(db,k,3+i,u,v)
    return k

class Review(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db=initialize(Path(t.name)/'demo')
        self.key=card(self.db,EDGES)
        self.x=n.suggest(self.db,Q)

    def snapshot(self):
        with self.db.tx() as c:return list(c.iterdump())

    def test_from_examples(self):
        d=self.db
        self.assertEqual(self.x['source_ids'],[1,2,3])
        self.assertTrue(n.tutor.empty(d.recall(Q)))
        before=self.snapshot()
        self.assertTrue(n.review(d,Q,self.x,G,B)['passed'])
        self.assertEqual(before,self.snapshot())
        act=n.review(d,Q,self.x,G,B,True)
        self.assertTrue(act['applied'])
        for q in (Q,G,'我平常冰滴如何浸泡？'):
            result=d.recall(q)
            self.assertEqual(result['decision'],'reference_only')
            self.assertFalse(result['facts'])
            self.assertEqual(result['references'][0]['pair_id'],act['pair_id'])
            d.indexed=False
            self.assertEqual(result,d.recall(q))
            d.indexed=True
        for q in (B,'我同事冰滴怎么浸泡？','我上次冰滴怎么浸泡？','我冰滴的浸泡设备坏了吗？','我冰滴时绿茶怎么浸泡？'):
            self.assertFalse(d.recall(q).get('references'),q)
        paired.withdraw(d,self.key,act['rev'],act['pair_id'])
        self.assertTrue(n.tutor.empty(d.recall(Q)))
        self.assertTrue(d.recall('我冷萃怎么浸泡？')['references'])

    def test_missing_side(self):
        paired.withdraw(self.db,self.key,6,2)
        self.assertIsNone(n.suggest(self.db,Q))
        with self.assertRaises(ValueError):n.review(self.db,Q,self.x,G,B,True)

    def test_no_cross_card(self):
        paired.withdraw(self.db,self.key,6,2)
        card(self.db,EDGES[1:2])
        self.assertIsNone(n.suggest(self.db,Q))

    def test_prefiltered_decoy_not_a_pass(self):
        for who in ('同事','邻居'):
            with self.assertRaisesRegex(ValueError,'预先过滤'):
                n.review(self.db,Q,self.x,G,'我冰滴时'+who+'怎么浸泡？',True)
            self.assertFalse(self.db.recall(Q).get('references'))

    def test_bad_control(self):
        before=self.snapshot()
        r=n.review(self.db,Q,self.x,G,'我通常冰滴怎么浸泡？',True)
        self.assertFalse(r['applied'])
        self.assertEqual(before,self.snapshot())

    def test_invalid(self):
        for q in (B,'我上次冰滴怎么浸泡','我朋友冰滴怎么浸泡','我冰滴浸泡几次',
                  '我冰滴不浸泡','我冰滴是浸泡吗？我想问其他事','我出差冰滴浸泡吗',
                  '我想了解冰滴浸泡的历史','我冰滴浸泡茶包吗','我冰滴浸泡浸泡？'):
            self.assertIsNone(n.suggest(self.db,q),q)
        with self.assertRaises(ValueError):n.review(self.db,Q,dict(self.x,id=100),G,B,True)
        with self.assertRaises(ValueError):n.review(self.db,Q,self.x,G,'我冰滴喝什么？',True)

    def test_stale(self):
        self.db.manage('pause',self.key,6)
        self.assertIsNone(n.suggest(self.db,Q))
        self.db.manage('resume',self.key,7)
        with self.assertRaises(ValueError):n.review(self.db,Q,self.x,G,B,True)

    def test_two_writers(self):
        def do(_):
            try:return n.review(self.db,Q,self.x,G,B,True)['applied']
            except ValueError:return False
        with ThreadPoolExecutor(2) as pool:self.assertEqual(sum(pool.map(do,range(2))),1)

    def test_work_and_encoder(self):
        d=initialize(self.db.home.parent/'work','work')
        self.assertIsNone(n.suggest(d,Q))
        self.db.bind_local(lambda _:[])
        self.assertIsNone(n.suggest(self.db,Q))
        with self.assertRaises(ValueError):n.review(self.db,Q,self.x,G,B,True)

    def test_nested_span(self):
        k=card(self.db,[('搭巴士','坐哪')])
        x=n.suggest(self.db,'我坐公交喜欢坐哪里？')
        self.assertEqual((x['id'],x['words']),(k,['坐公交','坐哪里']))
        self.assertIsNone(n.suggest(self.db,'我坐公交去剧院进场后坐哪里？'))
        self.assertIsNone(n.suggest(self.db,'我坐公交坐哪坐哪里？'))

    def test_one_side_unchanged(self):
        x=n.suggest(self.db,'我冰滴怎么研粉？',['磨粉|研粉'])
        self.assertEqual(x['words'],['冰滴','研粉'])
        self.assertEqual(x['source_ids'],[1])

    def test_custom(self):
        q='我拼图怎么收纳？'
        groups=['冰滴|拼图','磨粉|收纳']
        self.assertIsNone(n.suggest(self.db,q))
        x=n.suggest(self.db,q,groups)
        self.assertEqual(x['words'],['拼图','收纳'])
        self.assertIsNone(n.suggest(self.db,q,groups+['冷萃|拼图','浸泡|收纳','冰滴|收纳']))
        self.assertIsNone(n.suggest(self.db,q,['冰滴|积木','积木|拼图',groups[1]]))

    def test_two_sources(self):
        card(self.db,[('骑行','头盔')])
        self.assertIsNone(n.suggest(self.db,Q,['骑行|冰滴','头盔|浸泡']))

    def test_desk(self):
        k=card(self.db,[('弹钢琴','打拍子')])
        q='我练习钢琴时怎样打节奏？'
        result=desk.act(self.db,dict(op='ask',q=q,limit=1200))['result']
        self.assertEqual(result['near']['id'],k)
        self.assertFalse(result['packet']['block'])
        args=dict(q=q,draft=result['near'],good='我练习钢琴怎么打节奏？',bad='我练习钢琴时舞伴怎么打节奏？')
        for op in ('try-near','accept-near'):
            self.assertEqual(desk.act(self.db,dict(op=op,**args))['result']['applied'],op=='accept-near')
