import sqlite3
from unittest.mock import patch
from dieshi_trial import Store, MemoryPort, followup
from dieshi_trial.external import SQLiteBackend, ReferenceIndex
from dieshi_trial.store import initialize
from tests.test_rc24 import Pilot


class External(Pilot):
    def setUp(self):
        super().setUp()
        self.path=self.root.parent/'export.sqlite'
        self.c=sqlite3.connect(self.path)
        self.addCleanup(self.c.close)
        self.c.execute('CREATE TABLE dieshi_export(namespace TEXT,source_key TEXT,revision TEXT,note TEXT)')
        self.c.executemany('INSERT INTO dieshi_export VALUES(?,?,?,?)',[
            ('main','item','v1','车票夹在旧书里。'),('other','item','v1','别处的内容')])
        self.c.commit()
        self.reader=SQLiteBackend(self.path)
        self.idx=ReferenceIndex(self.db,'main',self.reader)
        self.ids=self.idx.stage([('item','车票')])

    def test_owner_lifecycle(self):
        self.assertEqual(self.idx.stage([('item','车票')]),self.ids)
        self.assertEqual(self.db.recall('车票')['state'],'miss')
        self.assertEqual(self.idx.preview(1)['note'],'车票夹在旧书里。')
        self.idx.review(1,1,'approve')
        self.assertIn('旧书',MemoryPort(self.db,'s','test').lookup('车票'))
        self.assertNotIn('旧书'.encode(),self.db.path.read_bytes())
        self.assertEqual(Store(self.root).recall('车票')['state'],'miss')
        self.assertRaises(ValueError,self.idx.review,1,1,'remove')
        self.idx.review(1,2,'pause')
        self.assertEqual(self.db.recall('车票')['state'],'miss')
        self.idx.review(1,3,'remove')
        self.assertEqual(self.idx.entries(),[])

    def test_same_revision_changed_content(self):
        self.idx.review(1,1,'approve')
        self.c.execute("UPDATE dieshi_export SET note='换了地方'")
        self.c.commit()
        self.assertEqual(self.db.recall('车票')['decision'],'abstain')
        self.idx.stage([('item','车票')])
        self.assertEqual(self.idx.entries()[0]['status'],'pending')
        self.assertRaises(ValueError,self.idx.review,1,1,'approve')
        self.idx.review(1,3,'approve')
        self.assertIn('换了地方',str(self.db.recall('车票')))

    def test_removed_source(self):
        self.idx.review(1,1,'approve')
        self.c.execute("DELETE FROM dieshi_export WHERE namespace='main'")
        self.c.commit()
        self.assertEqual(self.db.recall('车票')['decision'],'abstain')
        self.idx.review(1,2,'remove')

    def test_abort_batch(self):
        self.assertRaises(ValueError,self.idx.stage,[('item','新标签'),('absent','错误')])
        self.assertEqual(self.idx.entries()[0]['tags'],'车票')
        self.assertRaises(ValueError,ReferenceIndex,initialize(self.root.parent/'work','work'),'main',self.reader)

    def test_conflict_and_no_fetch(self):
        self.idx.review(1,1,'approve')
        self.card('车票放在柜子里','车票')
        with patch.object(self.reader,'fetch',side_effect=AssertionError) as spy:
            self.assertEqual(self.db.recall('车票')['state'],'conflict')
            self.assertEqual(self.db.recall('别查车票')['state'],'skip')
            spy.assert_not_called()

    def test_last_gate(self):
        k=self.card('纸船已下水','纸船')
        other=self.card('夜游结束','夜游')
        old=self.db.recall('纸船')
        self.db.link(k,2,other,2)
        self.db.manage('correct',other,2,'夜游另约')
        with patch.object(self.db,'_recall',return_value=old):
            self.assertEqual(self.db.recall('纸船'),followup.hold())
