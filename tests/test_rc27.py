from datetime import datetime
from unittest.mock import patch
from dieshi_trial.activity import ActivityPort
from dieshi_trial.logic import BJ
from tests.test_rc24 import Pilot


class Review27(Pilot):
    @patch('dieshi_trial.activity._now', return_value=datetime(2030,1,1,12,tzinfo=BJ))
    def test_missing_reference(self, clock):
        k=self.card('纸船顺流而下','纸船')
        port=ActivityPort(self.db,'trial',cues={('room','boat'):(k,2,('下雨',))})
        port.plan('a','boat',action='message',peer='room')
        self.db.teach(k,2,'今天下雨了',False)
        self.assertEqual(ActivityPort(self.db,'trial').attempt('a',permitted=True),'reference_required')
        self.assertEqual(port.attempt('a',permitted=True),'stale')
        port.plan('b','hello',action='message',peer='room')
        self.assertEqual(port.attempt('b',permitted=True),'reserved')

    def test_attitudes(self):
        self.card('我讨厌下雨','下雨')
        for q in ('我喜欢下雨','我不再反感下雨','我喜爱下雨了'):
            self.assertEqual(self.db.recall(q)['decision'],'abstain')
        for q in ('我是不是讨厌下雨？','我以前讨厌下雨。'):
            self.assertTrue(self.db.recall(q)['facts'])

    def test_bridge_and_conflict(self):
        self.card('铜铃声伴着蓝色旧船','海湾')
        self.card('蓝色旧船上放着苹果','码头')
        for i in range(2):
            for q in ('沿线找：铜铃声','帮我回顾一下海湾的事'):
                self.db.indexed=True
                actual=self.db.recall(q)
                self.db.indexed=False
                self.assertEqual(actual,self.db.recall(q))
                self.assertEqual(actual['state'],'conflict' if i else 'related')
            if not i:self.card('码头上空无一物','码头')

    def test_broad_never_returns_subset(self):
        from dieshi_trial.scale import seed
        seed(self.db,1800)
        result=self.db.recall('帮我回顾一下库存A00000的事')
        self.assertIn(result['state'],('partial','related'))
        if result.get('truncated'):
            self.assertFalse(result['references'])
