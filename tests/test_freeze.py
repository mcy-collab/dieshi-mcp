"""Portable handoff checks. All databases are temporary and synthetic."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from dieshi_trial import MemoryPort, classroom, courses, folio, paired, situations
from dieshi_trial.store import initialize

QUESTION = '怎样让红线跨屏继续画？'


class Freeze(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = initialize(Path(tmp.name)/'demo', owner='offline-pilot')

    def lesson_port(self, respond):
        k = courses.enroll(self.db, classroom.samples()[:1])[0]['id']
        self.db.manage('approve', k, 1)
        return MemoryPort(self.db, 'sample', 'plain', student=respond)

    def test_one_lookup_per_existing_lesson(self):
        with patch.object(classroom, 'student', wraps=classroom.student) as student:
            p = self.lesson_port(student)
            p.turn(QUESTION)
            self.assertEqual(student.call_count, 2)  # deliberate failed attempt, new questions
            lesson, = [c for c in self.db.cards() if c['kind']=='lesson']
            for state in ('pending','active','paused'):
                if state=='active':
                    self.db.assess(lesson['id'],1,'接缝处如何确认两块画布的坐标','文字字号')
                    self.db.manage('approve',lesson['id'],1)
                if state=='paused':
                    self.db.manage('pause',lesson['id'],2)
                with self.subTest(state=state), patch.object(courses,'matching',wraps=courses.matching) as query:
                    block = p.turn(QUESTION)['block']
                    self.assertEqual(student.call_count,2)
                    self.assertEqual(lesson['note'] in block,state=='active')
                    self.assertEqual(query.call_count,1)
                    self.assertNotIn('practice',block)

    def test_first_round_reuses_material_and_keeps_quiz_private(self):
        def answer(prompt):
            self.assertFalse(prompt['retry'])
            return dict(classroom.student(dict(prompt,retry=True)), answers='24|-5')
        port = self.lesson_port(answer)
        public = self.db.recall(QUESTION)
        with patch.object(courses,'matching',wraps=courses.matching) as query:
            block = port.turn(QUESTION)['block']
        self.assertIn('待核',block)
        self.assertNotIn('questions',block)
        self.assertEqual(self.db.recall(QUESTION),public)
        self.assertEqual(query.call_count,1)

    def test_explicit_quiz_and_manual_lookup_do_not_learn(self):
        student = Mock()
        port = self.lesson_port(student)
        with patch.object(courses,'submit', wraps=courses.submit) as submit:
            self.assertIn('questions',port.turn('练习题：红线跨屏')['block'])
            self.assertIn('平移',port.lookup(QUESTION))
            self.assertFalse(port.turn('别查红线跨屏')['block'])
            submit.assert_not_called()
            student.assert_not_called()
        self.assertEqual(self.db.recall('练习题：红线跨屏')['round'],1)

    def test_changed_material_cannot_create_lesson(self):
        def answer(prompt):
            self.db.manage('pause',1,2)
            return dict(classroom.student(dict(prompt,retry=True)), answers='24|-5')
        p = self.lesson_port(answer)
        with self.assertLogs('dieshi_trial',level='WARNING'):
            packet = p.turn(QUESTION, visible='old')
        self.assertEqual(packet, dict(action='clear',block=''))
        self.assertFalse(any(c['kind']=='lesson' for c in self.db.cards()))
        self.assertNotIn('平移',p.turn(QUESTION)['block'])

    def test_exhausted_does_not_repeat(self):
        def wrong(prompt):
            return dict(classroom.student(prompt), answers='999|999')
        student = Mock(side_effect=wrong)
        p = self.lesson_port(student)
        p.turn(QUESTION)
        p.turn(QUESTION)
        self.assertEqual(self.db.recall('练习题：红线跨屏')['practice'],'exhausted')
        student.reset_mock()
        with patch.object(courses,'matching',wraps=courses.matching) as query:
            block = p.turn(QUESTION)['block']
        self.assertEqual(query.call_count,1)
        student.assert_not_called()
        self.assertIn('平移',block)
        self.assertNotIn('questions',block)

    def test_cache_snapshot(self):
        db = folio.sample(self.db.home.parent/'journal')
        p = MemoryPort(db,'usage','demo',metrics=True,receipts=True)
        for key, read in [('zero',0),('unknown',None),('zero',0)]:
            p.receipt(**p.binding,request_id=key,input_tokens=256,output_tokens=2,cached_tokens=read)
        statements = []
        original = db.tx
        from contextlib import contextmanager
        @contextmanager
        def trace():
            with original() as c:
                c.set_trace_callback(statements.append)
                yield c
        with patch.object(db,'tx',trace):
            report = p.report()
        self.assertEqual(sum('from usage' in s.lower() for s in statements),1)
        self.assertEqual(report['host_usage']['requests'],3)
        self.assertEqual(report['cache_reported_input'],1280)
        self.assertEqual(report['cache_fraction'],0.2)
        statements.clear()
        with patch.object(db,'tx',trace):
            state = folio.state(db)
        self.assertEqual(sum('from usage' in s.lower() for s in statements),1)
        self.assertEqual(state['cache'],[1280,256])
        self.assertEqual(state['usage'],report)

    def teach(self, a, b):
        k = self.db.add('我先核对手边的记录。','手记',kind='owner')['id']
        situations.bind(self.db,k,1,'usual','整理','进度','比赛')
        self.db.manage('approve',k,2)
        lines = [f'我{a}怎么{b}？', f'我一般{a}会{b}吗？', f'我{a}用什么工具？',
                 f'我在外面怎么{b}？', f'我每次{a}都要{b}吗？']
        result = paired.exercise(self.db,k,3,lines,paired.infer(lines[:4]))
        self.assertTrue(result['applied'])
        return k, result

    def test_paraphrases(self):
        for a,b in [('腌菜','压石'),('上釉','支钉'),('装帧','锁线')]:
            k, pair = self.teach(a,b)
            for q in [f'我{a}{b}要怎么弄？',f'我{a}前总要{b}吗？',
                      f'我{a}的时候{b}要紧吗？',f'{b}这事我{a}时怎么弄？',
                      f'我{a}时，{b}该如何做呢？']:
                with self.subTest(question=q):
                    result = self.db.recall(q)
                    self.db.indexed = False
                    try:
                        self.assertEqual(self.db.recall(q),result)
                    finally:
                        self.db.indexed = True
                    self.assertEqual([x['id'] for x in result.get('references',[])],[k])
                    self.assertEqual(result['decision'],'reference_only')
                    self.assertFalse(result['facts'])
            paired.withdraw(self.db,k,pair['rev'],pair['pair_id'])
            self.assertFalse(self.db.recall(f'我{a}{b}要怎么弄？').get('references'))

    def test_no_crossing(self):
        self.teach('腌菜','压石')
        self.teach('上釉','支钉')
        for q in ['我上次腌菜压石要怎么弄？','我腌菜前邻居总要压石吗？','她腌菜压石要怎么弄？',
                  '我没腌菜压石要怎么弄？','我腌菜的时候压石要紧吗？她呢？','我腌菜压石要怎么弄比赛？',
                  '我腌菜压石要怎么弄坏？','我腌菜支钉要怎么弄？','我腌菜的时候压石几次？',
                  '我腌菜前总要去河边压石吗？','我腌菜压石要紧吗还是压石好？','我腌菜，厨师压石该怎么做？',
                  '我腌菜之前压石要怎么做？','我腌菜的时候压石要紧吗，替我下单','如果我腌菜前总要压石吗？']:
            with self.subTest(question=q):
                self.assertFalse(self.db.recall(q).get('references'))
