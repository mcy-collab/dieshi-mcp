from datetime import datetime
from unittest.mock import patch
from dieshi_trial import Store
from dieshi_trial.logic import BJ
from dieshi_trial.activity import ActivityPort
from dieshi_trial.continuity import exercise
from tests.test_rc24 import Pilot

GROUPS=[['胶卷','底片','菲林'],['保管','存放','储藏']]


class ConceptTests(Pilot):
    def setUp(self):
        super().setUp()
        self.k=self.card('抽屉里放着小铁盒','暗房用品')
        self.e=self.db.paraphrase(self.k,2,'胶卷怎么保管|底片存放在哪','胶卷如何冲洗')['id']
        self.db.manage('approve',self.e,1)
        self.q='菲林怎么储藏？'

    def test_scoped_opt_in(self):
        self.assertEqual(self.db.recall(self.q)['state'],'miss')
        self.db.bind_concepts(GROUPS)
        self.assertEqual(self.db.recall(self.q)['route'],'concepts')
        self.assertEqual(self.db.recall(self.q,mode='classic')['state'],'miss')
        self.assertEqual(Store(self.root).recall(self.q)['state'],'miss')
        self.assertFalse(self.db.recall('别查'+self.q).get('references'))
        self.assertFalse(self.db.recall('菲林呢？').get('references'))
        self.db.manage('pause',self.e,2)
        self.assertFalse(self.db.recall(self.q).get('references'))

    def test_counterexample(self):
        self.db.bind_concepts(GROUPS)
        ex=self.db.paraphrase(self.k,2,'保管胶卷的地方|哪里放着底片','胶卷存放禁忌')['id']
        self.db.manage('approve',ex,1)
        self.assertEqual(self.db.recall(self.q)['decision'],'abstain')

    def test_unresolved_link(self):
        self.db.bind_concepts(GROUPS)
        k=self.card('暂时放在别处','备用容器')
        self.db.link(self.k,2,k,2)
        self.db.manage('correct',k,2,'已经取走')
        self.assertEqual(self.db.recall(self.q)['decision'],'abstain')

    @patch('dieshi_trial.activity._now', return_value=datetime(2030,1,1,12,tzinfo=BJ))
    def test_association_change_and_cooldown(self,clock):
        k=self.db.add('一起去放纸船','纸船',kind='owner',who='us')['id']
        self.db.manage('approve',k,1)
        cues={('room','boat'):(k,2,('下雨',))}
        p=ActivityPort(self.db,'test',cues=cues,concepts=[['下雨','雨点']])
        text='窗台响起雨点声'
        cue=p.suggest('room',text,permitted=True)
        self.assertEqual(cue['reason'],'cue')
        self.assertEqual(p.suggest('room','没有雨点',permitted=True)['reason'],'skip')
        for event in ('one','two'):
            p.plan(event,'boat',action='message',peer='room',reference=cue['reference'])
        self.assertEqual(ActivityPort(self.db,'test',cues=cues).attempt('one',permitted=True),'stale')
        self.assertEqual(p.attempt('two',permitted=True),'reserved')
        p.outcome('two','confirmed',receipt='ok')
        clock.return_value=datetime(2030,1,2,12,tzinfo=BJ)
        self.assertEqual(p.suggest('room',text,permitted=True)['reason'],'cooldown')

    def test_window_and_withdrawal(self):
        p=ActivityPort(self.db,'demo')
        p.plan('trip','photo',action='visit')
        self.assertEqual(p.continuity('photo')['events'],[])
        p.attempt('trip',permitted=True)
        p.outcome('trip','confirmed',receipt='private123')
        p.reflect('trip','想冲照片',model='one',stage='tentative',source='self')
        reopened=ActivityPort(Store(self.root),'demo')
        reopened.reflect('trip','先保管底片',model='two',source='mixed',
                         stage='considered',previous=1,reason='重新考虑')
        data=p.continuity('photo')
        self.assertNotIn('private123',str(data))
        self.assertNotIn('想冲照片',str(data))
        self.assertEqual(data['events'][0]['view']['model'],'two')
        self.assertFalse(p.continuity('photo',peer='other')['events'])
        p.reflect('trip','撤销',model='two',source='self',stage='withdrawn',previous=2,reason='撤回')
        self.assertNotIn('view',reopened.continuity('photo')['events'][0])

    def test_cross_model_scoring(self):
        tasks=exercise()
        self.assertEqual(len(tasks),12)
        self.assertNotIn('expected',str(tasks))
        self.assertEqual(tasks,exercise())
        picks=['A']*len(tasks)
        scores=exercise(dict(one=picks,two=picks))
        self.assertEqual(scores['pairs'][0]['agreement'],12)
        self.assertLess(scores['scores']['one']['correct'],12)
        self.assertRaises(ValueError,exercise,dict(one=picks,two=['A']))

    def test_scoring_known_correct_and_disagreement(self):
        def answer(p):
            first=next(word for word in ('文字','当面','节拍器','人声','小组','独自') if word in p['prior'])
            return next(k for k,v in p['choices'].items() if first in v)
        correct=[answer(p) for p in exercise()]
        wrong=correct[:]
        wrong[0]='A' if wrong[0]!='A' else 'B'
        result=exercise(dict(one=correct,two=wrong))
        self.assertEqual(result['scores']['one'],dict(correct=12,distinct_history_pairs=3,correct_revision_pairs=6))
        self.assertEqual(result['scores']['two']['correct'],11)
        self.assertEqual(result['pairs'][0]['agreement'],11)
