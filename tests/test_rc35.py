from unittest.mock import patch
from tests.test_rc24 import Pilot
from dieshi_trial import Store,MemoryPort
from dieshi_trial.retention import Retention
from dieshi_trial.runtime import Runtime


class Cold(Pilot):
    def setUp(self):
        super().setUp()
        self.k=self.card('红色信封放在右边的抽屉里','信封')
        self.r=Retention(self.db)

    def test_archive_roundtrip(self):
        self.r.archive(self.k,2)
        db=Store(self.root)
        self.assertEqual(db.recall('信封')['state'],'miss')
        self.assertEqual(db.cards()[0]['note'],'')
        for op in ('approve','resume','correct'):
            self.assertRaises(ValueError,db.manage,op,self.k,3)
        Retention(db).restore(self.k,3)
        self.assertEqual(db.recall('信封')['state'],'miss')
        db.manage('approve',self.k,4)
        self.assertIn('右边',db.recall('信封')['facts'][0]['note'])

    def test_watched_only_and_refresh(self):
        self.card('灯在客厅','台灯')
        p=MemoryPort(self.db,'s','test',retention=self.r)
        runtime=Runtime(p)
        with patch('dieshi_trial.retention.time.time',return_value=1000) as t:
            self.r.watch(self.k,2,30)
            t.return_value+=20*86400
            self.assertIn('信封',p.turn('信封')['block'])
            t.return_value+=20*86400
            self.assertEqual(self.r.sweep(),[])
            t.return_value+=11*86400
            self.assertEqual(len(self.r.sweep()),1)
            self.assertEqual(self.db.recall('信封')['state'],'hit')
            self.assertEqual(len(runtime.maintenance()),1)
            self.assertEqual(runtime.maintenance(),[])
            self.assertEqual(self.db.recall('台灯')['state'],'hit')

    def test_dependencies_and_veto(self):
        self.db.teach(self.k,2,'家里的信封',False)
        self.assertRaises(ValueError,self.r.archive,self.k,2)
        k=self.card('纸船在海边','纸船')
        self.db.link(k,2,self.k,2)
        self.assertRaises(ValueError,self.r.archive,k,2)

    def test_conflict_after_selection(self):
        self.r.watch(self.k,2,30)
        self.card('信封已取走','信封')
        with patch('dieshi_trial.retention.time.time',return_value=3000000000):
            self.assertEqual(self.r.sweep(apply=True),[])
        self.assertEqual(self.db.recall('信封')['state'],'conflict')

    def test_new_revision_cancels_policy(self):
        self.r.watch(self.k,2,90)
        self.db.manage('evolve',self.k,2,'红色信封已经取走')
        self.assertRaises(ValueError,self.r.archive,self.k,3)
        with self.db.tx() as c:
            self.assertFalse(c.execute('SELECT * FROM aging').fetchall())

    def test_delete_cold(self):
        self.r.archive(self.k,2)
        self.db.manage('remove',self.k,3)
        self.assertEqual(self.db.cards(),[])
        with self.db.tx() as c:
            self.assertFalse(c.execute('SELECT * FROM cold').fetchall())
            self.assertFalse(c.execute('SELECT * FROM cues WHERE card=?',(self.k,)).fetchall())
        self.assertEqual(self.db.history()[0]['verb'],'remove')

    def test_corrupt_cold(self):
        self.r.archive(self.k,2)
        with self.db.tx(True) as c:
            c.execute("UPDATE cold SET packed=x'1234'")
        self.assertRaises(ValueError,self.r.restore,self.k,3)
        self.assertEqual(self.db.cards()[0]['status'],'archived')

    def test_erase_keeps_receipts(self):
        from dieshi_trial.journal import Journal
        from dieshi_trial.activity import ActivityPort
        a=ActivityPort(self.db,'writer')
        a.plan('event','trip',action='visit')
        a.attempt('event',permitted=True)
        a.outcome('event','confirmed',receipt='proof')
        a.reflect('event','参观了展览',model='alpha',source='self',stage='tentative')
        j=Journal(a,enabled=True)
        j.record('trip','喜欢展览',model='alpha',source='self',stage='considered',evidence=[('event',1)])
        self.assertRaises(ValueError,j.erase_notes,'trip',previous=1)
        self.assertRaises(ValueError,j.erase_notes,'trip',previous=2,confirm=True)
        self.assertEqual(j.erase_notes('trip',previous=1,confirm=True),2)
        self.assertNotIn('展览',str(j.history('trip'))+str(a.views('event',history=True)))
        self.assertEqual(j.handoff('trip')['action'],'clear')
        self.assertEqual(a.attempt('event',permitted=True),'duplicate')
