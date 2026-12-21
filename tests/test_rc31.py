from datetime import datetime,timedelta
from unittest.mock import patch
from dieshi_trial import MemoryPort,Store
from dieshi_trial.activity import ActivityPort
from dieshi_trial.encoder import LocalVectors
from dieshi_trial.logic import BJ
from tests.test_rc24 import Pilot


class Context(Pilot):
    def test_history(self):
        a=self.card('那天为座位发生争执','座位')
        b=self.card('第二天和好了','和好')
        c=self.card('约定先商量再排座','商量')
        self.db.annotate(a,2,'emotion')
        self.db.annotate(b,2,'fact',after=(a,2),relation='resolves')
        self.db.annotate(c,2,'promise',after=(b,2),relation='follows')
        r=Store(self.root).recall('座位')
        self.assertEqual(r['facts'],[])
        self.assertEqual([i['nature'] for i in r['references']],['emotion','fact','promise'])
        self.assertTrue(r['references'][0]['historical'])
        self.assertEqual(self.db.recall('和好')['references'][0]['earlier'][0]['id'],a)
        self.assertRaises(ValueError,self.db.annotate,a,2,'emotion',after=(c,2),relation='follows')
        self.db.manage('pause',b,2)
        self.assertEqual(self.db.recall('座位')['decision'],'abstain')

    def test_annotation_is_bound(self):
        k=self.card('坐船环游世界','环游')
        for nature in ('hypothesis','joke','opinion'):
            self.db.annotate(k,2,nature)
            self.assertEqual(self.db.recall('环游')['references'][0]['nature'],nature)
        self.db.manage('correct',k,2,'坐船去码头')
        self.assertEqual(self.db.recall('环游')['decision'],'abstain')
        self.db.annotate(k,3,'fact')
        self.assertEqual(self.db.recall('环游')['references'][0]['nature'],'fact')
        self.db.manage('remove',k,3)
        with self.db.tx() as c:
            self.assertFalse(c.execute('SELECT * FROM card_context').fetchall())

    def test_contradiction_then_removal(self):
        k=self.card('门牌为七号','门牌')
        j=self.card('更正为九号','新编号')
        self.db.annotate(j,2,'fact',after=(k,2),relation='contradicts')
        for word in ('门牌','新编号'):
            self.assertEqual(self.db.recall(word)['state'],'conflict')
        self.db.manage('remove',j,2)
        self.assertEqual(self.db.recall('门牌')['decision'],'abstain')
        self.db.annotate(k,2,'fact')
        self.assertEqual(self.db.recall('门牌')['decision'],'reference_only')

    def test_diagnostic(self):
        self.card('里面放着电影票','相册')
        p=MemoryPort(self.db,'id','test')
        h=p.explain('相册',visible=p.lookup('相册'))
        self.assertEqual(h['action'],'keep')
        self.assertEqual(h['added_chars'],0)
        self.assertNotIn('电影票',str(h))
        self.assertEqual(p.explain('不查相册')['reason'],'skip')
        self.assertEqual(MemoryPort(self.db,'id','test',limit=1).explain('相册')['reason'],'budget')

    def test_portable_vectors(self):
        k=self.card('铁盒子放在抽屉里','暗房用品')
        e=self.db.paraphrase(k,2,'胶卷怎么保管|底片存放在哪','胶卷如何冲洗')['id']
        self.db.manage('approve',e,1)
        words={'胶卷':[1,0,0],'底片':[1,0,0],'菲林':[.98,.02,0],
               '保管':[0,1,0],'存放':[0,1,0],'储藏':[0,1,.02],'冲洗':[0,0,1]}
        v=LocalVectors(words)
        self.db.bind_local(v)
        q='菲林怎么储藏？'
        r=self.db.recall(q)
        self.assertEqual(r['references'][0]['via'],'encoder')
        self.assertEqual(r['decision'],'reference_only')
        self.assertFalse(self.db.recall('菲林怎么冲洗？').get('references'))
        self.assertFalse(self.db.recall('菲林呢？').get('references'))
        self.assertEqual(Store(self.root).recall(q)['state'],'miss')
        def changed(batch):
            self.db.teach(k,2,q,False)
            return v(batch)
        self.db.bind_local(changed)
        self.assertEqual(self.db.recall(q)['state'],'skip')

    def test_bad_vectors(self):
        for v in ([0,0],[1,float('nan')],[1],[1,0,0]):
            self.assertRaises(ValueError,LocalVectors,{'家中':v,'屋里':[1,0]})


@patch('dieshi_trial.activity._now',return_value=datetime(2030,1,1,12,tzinfo=BJ))
class Feedback(Pilot):
    def setUp(self):
        super().setUp()
        self.k=self.db.add('海边放过纸船','纸船',kind='owner',who='us')['id']
        self.db.manage('approve',self.k,1)
        self.rules={(peer,'boat'):(self.k,2,('下雨',)) for peer in ('room','other')}
        self.p=ActivityPort(self.db,'test',cues=self.rules)

    def cue(self,peer='room'):
        return self.p.suggest(peer,'又下雨了',permitted=True)

    def test_passive_receipts(self,clock):
        p=self.p
        p.record_use('fetch','room','boat','recalled')
        self.assertEqual(self.cue()['reason'],'cue')
        self.assertEqual(p.usage('room','boat')['mentioned'],0)
        p.record_use('delivery','room','boat','mentioned')
        self.assertEqual(p.record_use('delivery','room','boat','mentioned'),'unchanged')
        self.assertRaises(ValueError,p.record_use,'delivery','other','boat','mentioned')
        self.assertEqual(self.cue()['reason'],'cooldown')
        self.assertEqual(self.cue('other')['reason'],'cue')
        clock.return_value+=timedelta(days=8)
        self.assertEqual(self.cue()['reason'],'cue')

    def test_mute_and_resume(self,clock):
        self.p.plan('plan','boat',peer='room',action='message',reference=self.cue()['reference'])
        p=ActivityPort(Store(self.root),'test',cues=self.rules)
        p.record_use('x','room','boat','mute')
        self.assertEqual(self.cue()['reason'],'muted')
        self.assertEqual(self.p.attempt('plan',permitted=True),'muted')
        p.record_use('y','room','boat','resume')
        self.assertEqual(self.p.attempt('plan',permitted=True),'stale')
        self.assertEqual(self.cue()['reason'],'cue')

    def test_nature_suppresses_cue(self,clock):
        self.db.annotate(self.k,2,'joke')
        self.assertEqual(self.cue()['reason'],'unavailable')

    def test_plain_queue_does_not_revive(self,clock):
        self.p.plan('hello','trip',peer='room',action='message')
        self.p.record_use('a','room','trip','mute')
        self.assertEqual(self.p.attempt('hello',permitted=True),'muted')
        self.p.record_use('b','room','trip','resume')
        self.assertEqual(self.p.attempt('hello',permitted=True),'stale')

    def test_actual_result(self,clock):
        self.p.plan('send','boat',peer='room',action='message',reference=self.cue()['reference'])
        self.assertEqual(self.p.attempt('send',permitted=True),'reserved')
        self.p.outcome('send','unknown')
        self.assertEqual(self.p.usage('room','boat')['mentioned'],0)
        self.p.outcome('send','confirmed',receipt='sent')
        self.assertEqual(self.p.usage('room','boat')['mentioned'],1)
        self.assertRaises(ValueError,self.p.record_use,'sent','room','boat','mentioned')
