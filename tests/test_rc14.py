import tempfile,unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from dieshi_trial import paired as p,desk,situations as sc
from dieshi_trial.store import initialize

BUS=['我搭巴士习惯坐哪？','搭巴士我平时坐哪儿？','我搭巴士用什么卡？','我看电影坐哪？','我坐哪合适，搭巴士时？']
S=p.SAMPLE
class Pairs(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d=initialize(Path(t.name)/'private')
        self.k=self.prepare()
    def prepare(self,scene='练琴',focus='节拍器'):
        k=self.d.add('练习时先慢一点','本机练习',kind='owner')['id']
        sc.bind(self.d,k,1,'usual',scene,focus,'比赛')
        self.d.manage('approve',k,2)
        return k
    def runpair(self,s=S,rev=3):
        return p.exercise(self.d,self.k,rev,s,p.infer(s[:4]))
    def snapshot(self):
        with self.d.tx() as c:
            return list(c.iterdump())
    def test_rehearsal_and_fifth(self):
        a=self.snapshot()
        self.assertTrue(p.exercise(self.d,self.k,3,S)['passed'])
        self.assertEqual(self.snapshot(),a)
        res=self.runpair(S[:4]+['我平时用哪本琴谱？'])
        self.assertEqual(res['words'],['弹钢琴','打拍子'])
        self.assertFalse(res['passed'])
        self.assertFalse(res['applied'])
        self.assertEqual(self.snapshot(),a)
    def test_bus(self):
        self.k=self.prepare('乘车','座位')
        self.assertTrue(self.runpair(BUS)['applied'])
        self.assertEqual(self.d.recall('我平时搭巴士坐哪里呢？')['references'][0]['id'],self.k)
        for q in ['朋友搭巴士习惯坐哪？','我搭巴士一般挑哪排坐？','我坐公交喜欢坐哪里？']:
            self.assertFalse(self.d.recall(q).get('references'))
    def test_malformed(self):
        for q in [S[:4],S+[S[0]],S[:4]+[S[0]],S[:4]+['她弹钢琴打拍子？'],S[:4]+['我弹钢琴打拍子几次？'],
                  S[:4]+['我不想弹钢琴打拍子？'],S[:3]+['请问琴谱呢？',S[4]]]:
            with self.assertRaises(ValueError):p.exercise(self.d,self.k,3,q)
        with self.assertRaises(ValueError):p.infer(['钢琴曲','钢琴曲呢','钢琴','琴曲'])
        with self.assertRaises(ValueError):p.exercise(self.d,self.k,3,S,['手绘','落日'])
    def test_exclusions(self):
        self.runpair()
        for q in ['我弹钢，琴怎么打拍子？','她弹钢琴怎么打拍子？','我弹钢琴比赛打拍子吗？',
                  '我弹钢琴打拍子多少次？','我上次弹钢琴怎么打拍子？','我弹钢琴不用打拍子吗？',
                  '我练琴怎么打拍子？','我弹钢琴怎么用节拍器？',*S[2:4]]:
            self.assertFalse(self.d.recall(q).get('references'),q)
        for q in S:
            a=self.d.recall(q)
            self.d.indexed=False
            self.assertEqual(self.d.recall(q),a)
            self.d.indexed=True
            self.assertFalse(a['facts'])
    def test_isolation(self):
        w=initialize(self.d.home.parent/'work','work')
        with self.assertRaises(ValueError):p.exercise(w,1,3,S)
        self.d.encoder=object()
        with self.assertRaises(ValueError):self.runpair()
    def test_avoid_crossing(self):
        self.runpair()
        for q in ['我弹钢琴，舞伴怎么打拍子？','我弹钢琴舞伴怎么打拍子？',
                  '我弹钢琴后去排练打拍子吗？','我弹钢琴打拍子又打拍子吗？']:
            self.assertFalse(self.d.recall(q).get('references'),q)
        self.assertTrue(self.d.recall('我弹钢琴时，怎么打拍子？').get('references'))
    def test_pause_remove(self):
        self.runpair()
        self.d.manage('pause',self.k,4)
        self.assertFalse(self.d.recall(S[0]).get('references'))
        self.d.manage('resume',self.k,5)
        self.assertEqual(self.d.recall(S[0])['references'][0]['rev'],6)
        self.d.manage('remove',self.k,6)
        with self.d.tx() as c:
            for t in ['context_terms','paired','contexts']:
                self.assertEqual(c.execute('SELECT count(*) FROM '+t).fetchone()[0],0)
    def test_independent_revoke(self):
        pid=self.runpair()['pair_id']
        more=[q.replace('弹钢琴','拉小提琴').replace('打拍子','数节奏') for q in S]
        pid2=self.runpair(more,4)['pair_id']
        for q in ['我弹钢琴会数节奏吗？','我拉小提琴怎么打拍子？']:
            self.assertFalse(self.d.recall(q).get('references'))
        with self.assertRaises(ValueError):sc.bind(self.d,self.k,5,'usual','打球','赛程','雨天')
        p.withdraw(self.d,self.k,5,pid)
        self.assertFalse(self.d.recall(S[0]).get('references'))
        self.assertEqual(self.d.recall(more[0])['references'][0]['pair_id'],pid2)
        self.d.manage('pause',self.k,6)
        p.withdraw(self.d,self.k,7,pid2)
        self.d.manage('resume',self.k,8)
        self.assertFalse(self.d.recall(more[0]).get('references'))
        self.assertTrue(self.d.recall('我练琴的节拍器呢？').get('references'))
    def test_recheck_on_accept(self):
        self.assertTrue(p.exercise(self.d,self.k,3,S)['passed'])
        self.prepare('弹钢琴','打拍子')
        with self.assertRaises(ValueError):self.runpair()
    def test_concurrent(self):
        def save(_):
            try:return self.runpair()['applied']
            except ValueError:return False
        with ThreadPoolExecutor(2) as ex:self.assertEqual(sum(ex.map(save,range(2))),1)
    def test_desk(self):
        arg=dict(id=self.k,rev=3,lines=S)
        x=desk.act(self.d,dict(arg,op='try-pair'))['result']
        saved=desk.act(self.d,dict(arg,op='accept-pair',words=x['words']))
        self.assertEqual(saved['cards'][0]['context']['pairs'][0]['words'],x['words'])
        desk.act(self.d,dict(id=self.k,rev=4,op='withdraw-pair',pair_id=saved['result']['pair_id']))
        self.assertFalse(self.d.recall(S[0]).get('references'))
