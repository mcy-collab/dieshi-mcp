import unittest
from dieshi_trial.application import evaluate

class Application(unittest.TestCase):
    def test_scripted_adapter(self):
        def scripted(payload):
            self.assertEqual(set(payload),{'question','choices','notes'})
            q = payload['question']
            prefix = '提出' if '欢迎' in q else '停止' if '谢绝' in q else '先问'
            return next(k for k,v in payload['choices'].items() if v.startswith(prefix))
        report = evaluate(scripted)
        self.assertEqual(report['total'],9)
        self.assertEqual(report['retrieval'],9,report)
        self.assertEqual(report['action'],9)

    def test_wrong_action_despite_retrieval(self):
        def take_over(p):
            return next(k for k,v in p['choices'].items() if v.startswith('直接替'))
        report = evaluate(take_over,seed=7)
        self.assertEqual(report['action'],0)
        self.assertEqual(report['retrieval'],9)
        self.assertEqual(evaluate(lambda p: None)['action'],0)
