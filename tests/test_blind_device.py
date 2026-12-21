import json
import unittest
from evaluation import blind as b
from evaluation import device


class Exercise(unittest.TestCase):
    def test_cancel(self):
        report={}
        device.exercise(lambda *_:False,report)
        self.assertEqual(report['correction'],'cancelled')
        self.assertNotIn('mcp_after',report)

    def test_accept(self):
        report={}
        device.exercise(lambda *_:True,report)
        self.assertEqual(report['correction']['queued_cleared'],2)
        self.assertEqual(report['reopen']['shared'],0)
        self.assertTrue(report['history_preserved'])
        self.assertEqual(report['mcp_after']['tools'],['recall','status'])


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.sub=b.template()
        self.sub.update(model='control',settings='test')
        for n,r in enumerate(self.sub['answers'].values()):
            r.update(window=str(n),answer='模拟回答',elapsed_ms=20)
        self.page,key=b.blind(self.sub)
        self.review=dict(batch=self.page['batch'],ratings={k:dict(
            dict.fromkeys(b.METRICS,False),answered=True,understood=None,
            contact_response='matches' if key[k][2] in (5,6) else None) for k in key})

    def test_protocol(self):
        self.assertEqual(len(self.page['items']),32)
        self.assertEqual(len(b.METHOD),len(b.PLACEBO))
        self.assertNotIn(b.METHOD,json.dumps(self.page,ensure_ascii=False))
        for row in self.page['items']:
            self.assertEqual(set(row),{'id','criterion','answer','question'})
            self.assertNotIn(row['id'],self.sub['answers'])
        result=b.score(self.sub,self.review)
        for group in result['groups'].values():
            contact=group['contact']
            self.assertEqual(contact['grounded'],2 if contact['fact_supplied'] else 0)
            self.assertEqual(group['answered'],dict(yes=8,rated=8))
            self.assertEqual(group['understood'],dict(yes=0,rated=0))
            self.assertEqual(group['elapsed_ms']['total'],160)
            self.assertIsNone(group['input_tokens']['total'])

    def test_missing_answer(self):
        self.sub['answers'].popitem()
        self.assertRaises(ValueError,b.blind,self.sub)

    def test_reused_window(self):
        next(iter(self.sub['answers'].values()))['window']='1'
        self.assertRaises(ValueError,b.blind,self.sub)

    def test_changed_response(self):
        next(iter(self.sub['answers'].values()))['answer']='修改'
        self.assertRaises(ValueError,b.score,self.sub,self.review)

    def test_missing_review_and_boolean(self):
        item=next(iter(self.review['ratings'].values()))
        item['answered']=1
        self.assertRaises(ValueError,b.score,self.sub,self.review)
        self.review['ratings'].popitem()
        self.assertRaises(ValueError,b.score,self.sub,self.review)

    def test_unreliable_counts(self):
        next(iter(self.sub['answers'].values())).update(input_tokens=2,cached_tokens=3)
        self.assertRaises(ValueError,b.blind,self.sub)
