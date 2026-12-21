import unittest,tempfile
from pathlib import Path
from dieshi_trial.store import initialize,Store
from dieshi_trial.fixture import seed
from dieshi_trial.play import run,replay

Q='破晓时在路上播放的那首叫什么？'
T='昨天的额度实际几点执行重置？'
D='2030-04-03'

class Evidence(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=initialize(Path(tmp.name)/'data')
        seed(self.db)

    def weak(self,q=Q):
        r=self.db.recall(q,D)
        self.assertEqual((r['state'],r['decision'],r['facts']),('weak','abstain',[]))
        self.assertNotIn('answer',r)
        return r['missing']

    def test_letter198(self):
        self.assertIn('破晓',self.weak())
        self.assertIn('路上',self.weak())
        self.assertNotIn('雨巷',str(self.db.recall(Q)))
        self.assertIn('实际执行时刻',self.weak(T))
    def test_replay(self):
        r=[x for _,x in replay()]
        self.assertEqual([x.get('answer') for x in r],[None,None,'六月风','07:42',None])
        self.assertEqual(r[-1]['state'],'miss')
    def test_title_is_not_time(self):
        self.db.manage('correct',1,2,'在路上播放了《破晓》。')
        self.assertIn('破晓',self.weak())
    def test_time_is_not_place(self):
        self.db.manage('correct',1,2,'破晓时播放了《路上》。')
        self.assertEqual(self.weak(),['路上'])
    def test_do_not_join(self):
        self.db.manage('correct',1,2,'破晓时播放了《春》。')
        other=self.db.add('路上播放了《秋》。','另一次',kind='fixture')
        self.db.manage('approve',other['id'],1)
        self.db.link(1,3,other['id'],2)
        self.weak()
    def test_alias_not_evidence(self):
        self.db.teach(1,2,Q,True)
        self.weak()
        self.db.teach(1,2,Q,False)
        self.assertEqual(self.db.recall(Q)['state'],'skip')
    def test_date_binding(self):
        self.db.manage('correct',1,2,'破晓时在路上播放了《春》。')
        self.assertIn('对应日期',self.weak('昨天'+Q))
    def test_revoke_after_restart(self):
        self.db.manage('correct',1,2,'拂晓时途中播放了《春》。')
        self.assertEqual(self.db.recall(Q)['answer'],'春')
        self.db.manage('correct',1,3,'那首歌不确定。')
        self.db=Store(self.db.home)
        self.weak()
    def test_negative(self):
        self.db.manage('correct',1,2,'破晓时在路上没有播放《六月风》。')
        self.weak()
    def test_time_guard(self):
        for rev,note in enumerate(['额度预计于12:00完成重置。','额度已于25:00完成重置。','额度已于07:42完成重置。后来撤回。'],2):
            self.db.manage('correct',5,rev,note)
            self.weak(T)
    def test_extra_constraint(self):
        self.db.manage('correct',1,2,'破晓时在路上播放了《六月风》。')
        self.weak('周日'+Q)
        self.weak('我和同学'+Q)
    def test_count(self):
        self.weak('那首歌播放多少次？')
    def test_work(self):
        db=initialize(self.db.home.parent/'work','work')
        seed(db)
        r=db.recall(Q)
        self.assertEqual(r['state'],'weak')
        self.assertFalse(any(k in str(r) for k in ['雨巷','via','record_day']))
    def test_wrong_old_key(self):
        self.assertEqual(run('grade',answers='BCDADBDC')['wrong'],[1])
    def test_unchecked(self):
        self.assertEqual(self.db.recall('红线')['decision'],'reference_only')

    def test_explicit_count(self):
        self.db.manage('correct',1,2,'那首歌累计播放了0次。')
        self.assertEqual(self.db.recall('那首歌播放多少次？')['answer'],'0次')
        self.weak('昨天那首歌播放几次？')
    def test_road_does_not_imply_driver(self):
        self.db.manage('correct',1,2,'破晓时在路上播放了《春》。')
        self.weak('破晓时开车时播放的那首叫什么？')
    def test_not_assumed_from_date_of_recording(self):
        self.db.manage('correct',5,2,'额度已于07:42完成重置。')
        self.assertEqual(self.db.recall(T,D)['answer'],'07:42')
        self.assertEqual(self.db.recall(T,'2030-04-04')['state'],'miss')
