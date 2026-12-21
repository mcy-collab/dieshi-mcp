"""Public pilot regressions, synthetic data only."""
from pathlib import Path
import tempfile
import unittest
from dieshi_trial import MemoryPort, Store
from dieshi_trial.setup import SOURCE, setup
from dieshi_trial.inbox import queue
from dieshi_trial.rpc import tools, call
from dieshi_trial.version import RELEASE


class PublicPilot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/'虚构 测试'
        setup(self.root)
        self.db = Store(self.root)
        self.p = MemoryPort(self.db,'s','demo')

    def add(self,note,tags,topic='custom'):
        k=self.db.add(note,tags,topic=topic)['id']
        self.db.manage('approve',k,1)
        return k

    def ask(self,q):
        return call(self.db,tools(self.db,False),'recall',dict(query=q))

    def test_short_questions(self):
        k=self.add('风铃编号为七号。','风铃编号')
        for q in ['我的风铃是几号呀？','我的风铃几号？','风铃是几号来着？','上次说的风铃几号啊？']:
            with self.subTest(q=q):
                self.assertIn('七号',self.p.before_reply(q)['block'])
                self.assertEqual(self.ask(q)['facts'][0]['id'],k)
        for q in ['别查风铃是几号呀？','今天几号？','风铃几号送的？','今天风铃几号？']:
            self.assertNotIn('七号',self.p.before_reply(q)['block'])
        self.db.manage('correct',k,2,'风铃编号为九号。','风铃编号')
        self.assertIn('九号',self.p.before_reply('风铃几号？')['block'])
        self.db.manage('pause',k,3)
        self.assertEqual(self.p.before_reply('风铃几号？')['action'],'clear')

    def test_similar_names(self):
        first=self.add('风铃编号为七号。','风铃编号')
        second=self.add('小风铃编号为八号。','小风铃+编号')
        for q,k in [('小风铃编号',second),('我的小风铃是几号？',second),('我的风铃是几号？',first)]:
            self.assertEqual([f['id'] for f in self.ask(q)['facts']],[k])
        self.assertFalse(self.ask('红风铃是几号？')['facts'])
        for q in ['风铃和小风铃是几号？','风铃、音乐盒是几号？']:
            self.assertFalse(self.ask(q)['facts'])

    def test_different_topics(self):
        self.add('曲目编号为七号。','曲目编号')
        k=self.db.add('曲目编号为八号。','编号+曲目',topic='music')['id']
        self.assertFalse(queue(self.db)[0]['batch'])
        self.db.manage('approve',k,1)
        for q in ['曲目编号','我的曲目是几号？']:
            result=self.ask(q)
            self.assertEqual(result['state'],'conflict')
            self.assertEqual(result['facts'],[])
        self.db.manage('pause',k,2)
        self.assertEqual(len(self.ask('曲目编号')['facts']),1)

    def test_tone(self):
        self.add('工作间隙可以轻松回答。','语气',topic='tone')
        p=MemoryPort(self.db,'s','demo',warm=True)
        for n in range(5):p.engineering_event(**p.binding,event_id=str(n))
        for q in ['继续排查这个问题','再检查一下结果','继续跑测试','先复核一下']:
            self.assertEqual(p.turn(q)['action'],'clear',q)
        self.assertIn('轻松',p.turn('终于写完正式汇报了，陪我聊一会吧')['block'])

    def test_public_install(self):
        self.assertEqual((SOURCE/'LICENSE').read_bytes(),(SOURCE/'NOTICE.md').read_bytes())
        for path in ('LICENSE','NOTICE.md','README.md'):
            self.assertIn('无需邀请',(SOURCE/path).read_text(encoding='utf-8'))
        self.assertIn(RELEASE,(SOURCE/'README.md').read_text(encoding='utf-8'))
        self.add('风铃编号为七号。','风铃编号')
        config=setup(self.root,existing=True)
        self.assertNotIn('--candidates',config['mcpServers']['dieshi']['args'])
        self.assertEqual(Store(self.root).status()['counts'],{'active':1})

    def test_frontend_capture_opt_in(self):
        self.p.turn('我喜欢蓝风铃')
        self.assertFalse(queue(self.db))
        p=MemoryPort(self.db,'s','demo',capture=True)
        for q in ['早安','我喜欢蓝风铃','谢谢你','今天换了个窗','记住：书在二楼']:
            p.turn(q)
        self.assertEqual({row['note'] for row in queue(self.db)},{'我喜欢蓝风铃','书在二楼'})
        self.assertFalse(self.ask('蓝风铃')['facts'])
