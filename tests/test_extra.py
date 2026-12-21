import os,tempfile,unittest,json,subprocess,sys
from pathlib import Path
from dieshi_trial.play import run
from dieshi_trial.store import initialize
from dieshi_trial.fixture import seed
from dieshi_trial.rpc import Protocol

class Extra(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d=Path(tmp.name)
        self.db=initialize(self.d/'data')
        seed(self.db)

    def test_quiz(self):
        off,literal,on=[run('quiz',arm=arm)['rows'] for arm in ('off','literal','on')]
        self.assertEqual(len(off),8)
        self.assertTrue(all(not r['evidence'] for r in off))
        self.assertEqual([r['question'] for r in off],[r['question'] for r in on])
        self.assertEqual(literal[0]['evidence']['state'],'miss')
        self.assertEqual(on[0]['evidence']['state'],'weak')
        self.assertEqual(on[4]['evidence']['state'],'miss')
        self.assertEqual(len(literal[5]['evidence']['facts']),1)
        self.assertEqual(len(on[5]['evidence']['facts']),2)
        self.assertIn('≤ 32',on[7]['evidence']['calculation'])
        self.assertEqual(run('grade',answers='DCDADBDC')['score'],8)
        with self.assertRaises(ValueError):run('grade',answers='test')

    def test_blocked_tone(self):
        for i in range(8):self.db.event('x',str(i))
        self.assertNotIn('tone',self.db.recall('继续','2026-01-01','other',True))
        self.assertNotIn('tone',self.db.recall('继续','2026-01-01','x',False))

    def test_expired_link(self):
        self.db.link(3,2,5,2)
        self.assertNotIn('额度',str(self.db.recall('红线','2030-04-04')))
        self.assertIn('额度',str(self.db.recall('红线','2030-04-02')))

    def test_old_cue(self):
        self.db.manage('correct',1,2,'试卷改为新题','钥匙扣')
        self.assertNotIn('新题',str(self.db.recall('天没亮我放给你听的曲子叫什么？')))
        self.assertIn('新题',str(self.db.recall('钥匙扣')))

    def test_disable_work_writes(self):
        db=initialize(self.d/'work','work')
        self.assertNotIn('lesson',[t['name'] for t in Protocol(db,True).available])
        self.assertEqual(len(Protocol(db).available),2)

    def test_bad_json_then_recover(self):
        script=Path(__file__).resolve().parents[1]/'trial.py'
        inp=b'not JSON\n'+b'x'*70000+b'\n{"jsonrpc":"2.0","id":9,"method":"ping"}\n'
        r=subprocess.run([sys.executable,'-B',str(script),'--root',str(self.db.home),'mcp'],input=inp,capture_output=True,check=True)
        first,second,third=map(json.loads,r.stdout.splitlines())
        self.assertEqual(first['error']['code'],-32700)
        self.assertEqual(second['error']['code'],-32700)
        self.assertEqual(third['result'],{})

    def test_two_roots(self):
        second=initialize(self.d/'other')
        a=second.add('试卷换成晚风','那首歌')
        second.manage('approve',a['id'],1)
        self.assertNotIn('晚风',str(self.db.recall('那首歌')))
        self.assertNotIn('雨巷',str(second.recall('那首歌')))
