from contextlib import closing
import sqlite3
from unittest.mock import patch
from dieshi_trial import postings
from dieshi_trial.studio import seed_studio, QUESTION
from tests.test_rc24 import Pilot

class ReviewIndex(Pilot):
    def setUp(self):
        super().setUp()
        seed_studio(self.db)

    def compare(self):
        self.db.indexed=False
        scan=self.db.recall(QUESTION, _review=True)
        self.db.indexed=True
        actual=self.db.recall(QUESTION, _review=True)
        self.assertEqual(scan,actual)
        return actual

    def test_exact_and_compound(self):
        self.card('不能拆开这个复合条件','关心+运动')
        self.card('仅有例外','例外')
        self.card('个人选择','自 主；安静')
        with patch.object(postings,'review_rows',wraps=postings.review_rows) as spy:
            self.assertEqual({r['id'] for r in self.compare()['references']},{1,2,3,4,10})
            spy.assert_called_once()

    def test_do_not_clip_conflict(self):
        for i in range(12):
            self.card('额外记录'+str(i),'关心，标签'+str(i))
        self.assertTrue(self.compare()['truncated'])
        self.card('互相矛盾的记录','标签11，关心')
        self.assertEqual(self.compare()['state'],'conflict')

    def test_pending_link(self):
        self.db.link(1,2,2,2)
        self.db.manage('correct',2,2,'现在我自己规划路线')
        self.assertEqual(self.compare()['decision'],'abstain')

    def test_outdated_index(self):
        with closing(sqlite3.connect(self.db.path)) as c, c:
            c.execute("UPDATE cards SET tags='牵挂' WHERE id=7")
        with patch.object(postings,'review_rows',side_effect=AssertionError):
            self.assertIn(7,{r['id'] for r in self.compare()['references']})

    def test_other_lanes_dates_and_status(self):
        for options in (dict(lane='study'),dict(lane='story'),dict(on_day='2001-01-02')):
            k=self.db.add('非当轮资料'+str(len(self.db.cards())),'关心',origin='示例',**options)['id']
            self.db.manage('approve',k,1)
        self.db.manage('pause',3,2)
        self.assertEqual({r['id'] for r in self.compare()['references']},{1,2,4})
