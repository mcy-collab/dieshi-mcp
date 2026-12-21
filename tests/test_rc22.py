import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from dieshi_trial import MemoryPort, Store
from dieshi_trial.setup import setup
from dieshi_trial.inbox import queue, approve


class Release(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name).resolve() / 'pilot'
        setup(root)
        self.db = Store(root)
        self.port = MemoryPort(self.db,'s','demo')
        k = self.db.add('风铃编号为七号。','风铃编号')['id']
        self.db.manage('approve',k,1)

    def test_questions(self):
        for q in ['我的风铃是几号？','上次说的风铃是几号？','风铃的编号是多少？']:
            with patch.object(self.db,'recall',wraps=self.db.recall) as spy:
                self.assertIn('七号',self.port.before_reply(q)['block'],q)
                self.assertEqual(spy.call_count,1)
        for q in ['今天几号？','我的风铃是几号送的？','不用查我的风铃是几号？','我的音乐盒是几号？']:
            self.assertNotIn('七号',self.port.before_reply(q)['block'],q)
        self.assertEqual(self.port.before_reply('我的风铃是几号？',sufficient=True)['action'],'clear')
        self.assertFalse(self.db.recall('我的风铃是几号？',literal=True)['facts'])

    def test_overlap(self):
        k=self.db.add('风铃编号为八号。','其他标签，风铃+编号')['id']
        rows=queue(self.db)
        self.assertFalse(rows[0]['batch'])
        with self.assertRaises(ValueError): approve(self.db,rows)
        self.db.manage('approve',k,1)
        for q in ('风铃编号','我的风铃是几号？'):
            result=self.db.recall(q)
            self.assertEqual(result['state'],'conflict')
            self.assertFalse(result['facts'])
        self.db.manage('pause',k,2)
        self.assertEqual(len(self.db.recall('风铃编号')['facts']),1)

    def test_compound_first(self):
        self.db.add('音乐盒编号为六号','编号+音乐盒')
        self.db.add('音乐盒编号为九号','音乐盒+编号')
        self.assertTrue(all(not r['batch'] for r in queue(self.db)))

    def test_other_subject(self):
        self.db.add('音乐盒编号为六号','音乐盒+编号')
        self.assertTrue(queue(self.db)[0]['batch'])
