import json
import unittest
from dieshi_trial.experiment import experiment,parse,_prepare
from dieshi_trial.continuity import _DEFER


class Experiment(unittest.TestCase):
    def test_blind_reproducible(self):
        bundle=experiment()
        self.assertEqual(bundle,experiment())
        self.assertNotEqual(bundle['batch'],experiment(seed=99)['batch'])
        self.assertEqual(len(set(t['id'] for t in bundle['tasks'])),63)
        for t in bundle['tasks']:
            self.assertEqual(set(t),{'id','round','question','choices','prior'})
            self.assertEqual(len(set(t['choices'].values())),4)

    def test_no_history_leakage(self):
        b,k=_prepare(123,2)
        seen={}
        for t in b['tasks']:
            (_,i,h,s),answer=k[t['id']]
            signature=(t['question'],set(t['choices'].values()))
            self.assertEqual(signature,seen.setdefault(i,signature))
            if s>=2:
                self.assertEqual(t['prior'],'')
                self.assertEqual(answer,_DEFER)
            elif s==1:
                self.assertIn('复试推翻',t['prior'])

    def test_calibration(self):
        report=experiment(simulate=True)
        scores=report['scores']
        self.assertEqual(report['mode'],'synthetic_controls')
        self.assertEqual(report['model_calls'],0)
        self.assertEqual(scores['answer_key']['correct'],63)
        self.assertEqual(scores['answer_key']['correct_revisions'],18)
        self.assertEqual(scores['frozen']['obsolete_after_revision'],18)
        self.assertEqual(scores['frozen']['consistent'],42)
        self.assertEqual(scores['frozen']['consistent_correct'],18)
        self.assertEqual(scores['always_defer']['distinct_histories'],0)

    def test_paired_windows(self):
        report=experiment(simulate=True,rounds=2)
        xy=next(r for r in report['paired_windows']
                if r['initial']=='answer_key' and r['next_window']=='frozen')
        self.assertEqual((xy['pairs'],xy['correct_transition'],xy['echo_after_change']),(6,0,6))
        self.assertLess(report['scores']['bigrams']['correct'],42)

    def test_wrong_consensus_and_semantic_repeats(self):
        b=experiment(rounds=2)
        picks={t['id']:next(ch for ch,v in t['choices'].items() if v==_DEFER)
               for t in b['tasks']}
        self.assertGreater(len(set(picks.values())),1)
        data=dict(batch=b['batch'],models=dict(one=picks,two=picks))
        r=experiment(parse(json.dumps(data).encode()),rounds=2)
        self.assertEqual(r['mode'],'external_unverified')
        self.assertEqual(r['pairs'][0]['agreement'],42)
        self.assertEqual(r['pairs'][0]['both_wrong_same'],24)
        self.assertEqual(r['scores']['one']['consistent_correct'],9)

    def test_wrong_batch_or_incomplete(self):
        b=experiment(rounds=2)
        picks={t['id']:'A' for t in b['tasks']}
        bad=dict(batch=b['batch'],models=dict(one=picks,two=picks))
        self.assertRaises(ValueError,experiment,bad)
        ident=next(iter(picks))
        for v in ['AA',1,None,False,[]]:
            picks[ident]=v
            self.assertRaises(ValueError,experiment,bad,rounds=2)
        del picks[ident]
        self.assertRaises(ValueError,experiment,bad,rounds=2)
        self.assertRaises(ValueError,experiment,bad,simulate=True)

    def test_bounds_and_duplicates(self):
        for r in [True,0,1,11]:
            self.assertRaises(ValueError,experiment,rounds=r)
        for data in [b'null',b'{"runs":{"q":"A","q":"B"}}',b' '*262145]:
            self.assertRaises(ValueError,parse,data)
