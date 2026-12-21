import tempfile
import unittest
from pathlib import Path
from dieshi_trial.port import MemoryPort
from dieshi_trial.store import initialize

EXAMPLE = '终于写完正式汇报了，陪我聊会儿吧'

class Transition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = initialize(Path(tmp.name)/'test')
        k = self.db.add('轻松一点。','语气',kind='owner',topic='tone')['id']
        self.db.manage('approve',k,1)
        self.n = 0

    def port(self, count=5, warm=True):
        self.n += 1
        p = MemoryPort(self.db,str(self.n),'local',warm=warm)
        for i in range(count):
            p.engineering_event(**p.binding,event_id=str(i))
        return p

    def test_exact_and_cooldown(self):
        p = self.port()
        self.assertIn('轻松',p.turn(EXAMPLE)['block'])
        self.assertNotIn('轻松',p.turn(EXAMPLE)['block'])

    def test_short_job(self):
        for q in [EXAMPLE,'报告写完了，陪我聊会儿吧！','终于写完了，陪我聊会儿吧']:
            self.assertIn('轻松',self.port(1).turn(q)['block'],q)
        self.assertNotIn('轻松',self.port(0).turn(EXAMPLE)['block'])
        self.assertNotIn('轻松',self.port(warm=False).turn(EXAMPLE)['block'])

    def test_boundaries(self):
        for q in ['正式汇报','先写完正式汇报再陪我聊天','别陪我聊天','继续写代码',
                  '如果写完正式汇报了，陪我聊会儿吧','她说“'+EXAMPLE+'”',
                  EXAMPLE+'，先给正式结论','继续测试','还没写完，陪我聊会儿吧',
                  '写完了，别陪我聊了','不要调用记忆，'+EXAMPLE]:
            self.assertNotIn('轻松',self.port().turn(q)['block'],q)
        p = self.port()
        p.turn('勿扰')
        self.assertNotIn('轻松',p.turn(EXAMPLE)['block'])

    def test_host(self):
        self.assertIn('轻松',self.port(1).turn('收工，咱说说别的',interaction='chat')['block'])
        for q,mode in [(EXAMPLE,'work'),('正式回答','chat'),('继续吧','unknown'),('继续写代码','chat')]:
            self.assertNotIn('轻松',self.port().turn(q,interaction=mode)['block'])
