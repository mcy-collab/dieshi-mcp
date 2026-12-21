import unittest,tempfile
from pathlib import Path
from dieshi_trial import situations as sc,paired
from dieshi_trial.store import initialize

class Relative(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.db=initialize(Path(t.name)/'pilot')
    def add(self,day):
        k=self.db.add('我先听摘要。'+str(len(self.db.cards())),'日程',kind='owner')['id']
        sc.bind(self.db,k,1,'once' if day else 'usual','赶工','进展','行程',day)
        self.db.manage('approve',k,2)
        return k
    def query(self,term):
        def ask():return self.db.recall('我'+term+'赶工怎么听进展？',ref='2026-03-01')
        self.db.indexed=False
        r=ask()
        self.db.indexed=True
        self.assertEqual(r,ask())
        return r.get('references',[])
    def test_relative(self):
        self.add('')
        self.assertFalse(self.query('上次'))
        a=self.add('2026-02-27')
        self.assertFalse(self.query('昨天'))
        b=self.add('2026-02-28')
        self.add('2026-03-02')
        for term,key in [('前天',a),('昨天',b),('上次',b),('上回',b)]:
            self.assertEqual(self.query(term)[0]['id'],key)
        for term in ['上上次','那天','昨天和前天','上次平时','上次和那天']:
            self.assertFalse(self.query(term))
        self.add('2026-02-28')
        self.assertFalse(self.query('上次'))
        self.db.manage('pause',b,3)
        self.assertEqual(self.query('上次')[0]['on_day'],'2026-02-28')
    def test_new_expressions(self):
        for u,v in [('晒青','翻篾'),('赶圩','扎篓'),('上釉','支钉')]:
            k=self.add('')
            lines=[f'我{u}怎么{v}？',f'我一般{u}会{v}吗？',f'我{u}用什么工具？',f'我在外面怎么{v}？',f'我每次{u}都要{v}吗？']
            def matches(q):return [r['id'] for r in self.db.recall(q).get('references',[])]
            t=paired.exercise(self.db,k,3,lines)
            self.assertFalse(matches(lines[0]))
            done=paired.exercise(self.db,k,3,lines,t['words'])
            self.assertEqual(matches(f'我{u}通常怎么{v}？'),[k])
            for s in lines[2:4]+[f'朋友{u}怎么{v}？',f'我上次{u}怎么{v}？']:
                self.assertFalse(matches(s))
            paired.withdraw(self.db,k,done['rev'],done['pair_id'])
            self.assertFalse(matches(lines[0]))
