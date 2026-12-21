import tempfile,unittest
from pathlib import Path
from dieshi_trial.store import initialize
from dieshi_trial import classroom,courses
from dieshi_trial.companion import Companion
Q='怎样让红线跨屏继续画？'
class Host(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.db=initialize(Path(d.name)/'demo',owner='offline-pilot')
        k=courses.enroll(self.db,classroom.samples())[0]['id']
        self.db.manage('approve',k,1)
        self.bot=Companion(self.db,'one','cli',student=classroom.student,warm=True)
    def test_learning(self):
        first=self.bot.turn(Q)
        self.assertIn('待核',first['block'])
        child=[c for c in self.db.cards() if c['kind']=='lesson'][0]
        self.assertEqual(child['status'],'pending')
        self.assertNotIn(child['note'],self.bot.turn(Q)['block'])
        self.db.assess(child['id'],1,'接缝处如何确认两块画布的坐标','文字字号')
        self.db.manage('approve',child['id'],1)
        self.assertIn(child['note'],self.bot.turn(Q)['block'])
        self.db.feedback(child['id'],2,False,'不适合旋转')
        packet=self.bot.turn(Q)['block']
        self.assertNotIn(child['note'],packet)
        self.assertIn('平移',packet)
    def test_visible(self):
        bot=Companion(self.db,'two','cli')
        block=bot.turn(Q)['block']
        self.assertTrue(block)
        self.assertEqual(bot.turn(Q,block)['action'],'keep')
        self.assertEqual(bot.turn('别查了',block),dict(action='clear',block=''))
        self.assertEqual(bot.turn(Q)['action'],'replace')
        self.assertFalse([c for c in self.db.cards() if c['kind']=='lesson'])
    def test_receipts(self):
        r=self.bot.receipt
        def send(n,c,platform='cli'):
            return r(session_id='one',platform=platform,request_id=n,input_tokens=500,output_tokens=7,cached_tokens=c)
        self.assertIsNone(send('z',5,'other'))
        self.assertIsNone(self.bot.report()['cache_fraction'])
        self.assertTrue(send('x',50)['added'])
        self.assertFalse(send('x',50)['added'])
        send('y',None)
        self.assertEqual(self.bot.report()['cache_fraction'],.1)
        self.assertEqual(self.bot.report()['host_usage']['requests'],2)
    def test_busy(self):
        k=self.db.add('可以问问要不要亲亲。','语气',kind='owner',topic='tone')['id']
        self.db.manage('approve',k,1)
        start=self.bot.engineering_event
        for n in range(5):start(session_id='one',platform='other',event_id=str(n))
        self.assertFalse(self.bot.turn('陪我聊聊吧')['block'])
        for n in range(5):start(**self.bot.binding,event_id=str(n))
        self.assertFalse(self.bot.turn('正式汇报')['block'])
        self.assertIn('亲亲',self.bot.turn('陪我聊聊吧')['block'])
        self.assertFalse(self.bot.turn('陪我聊聊吧')['block'])
    def test_budget(self):
        b=Companion(self.db,'small','cli',student=classroom.student,limit=10)
        self.assertFalse(b.turn(Q)['block'])
        self.assertFalse([c for c in self.db.cards() if c['kind']=='lesson'])
