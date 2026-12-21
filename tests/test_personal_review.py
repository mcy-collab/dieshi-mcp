"""Fresh databases with fictional notes only."""
import json
from pathlib import Path
from unittest.mock import patch, Mock

from dieshi_trial import MemoryPort, Store
from dieshi_trial.runtime import Runtime
from dieshi_trial.store import initialize
from dieshi_trial.studio import CARDS, QUESTION, seed_studio
from tests.test_rc24 import Pilot

CASES = json.loads((Path(__file__).resolve().parents[1]/'evaluation'/'review_cases.json').read_text())
SPOKEN = CASES['spoken'][0]


def records(slot):
    if '\n{' not in slot['block']:
        return {}
    result = json.loads(slot['block'].split('\n',1)[1])
    return {r['id']: (r['rev'], r['note']) for group in ('references', 'facts')
            for r in result.get(group, [])}


class PersonalReview(Pilot):
    def setUp(self):
        super().setUp()
        seed_studio(self.db)
        self.port = MemoryPort(self.db, 'demo', 'cli', personal_review=True)
        self.runtime = Runtime(self.port)

    def request(self, q, event='event', **changes):
        kwargs = dict(self.port.binding, event=event)
        kwargs.update(changes)
        return self.runtime.request([dict(role='user', content=q)], **kwargs)

    def test_opt_in_only(self):
        off = MemoryPort(self.db, 'demo', 'cli')
        self.assertEqual(off.before_reply(QUESTION)['action'], 'clear')
        self.assertFalse(off.lookup(SPOKEN))
        self.assertFalse(self.db.recall(SPOKEN).get('references'))
        self.assertRaises(ValueError, MemoryPort, self.db, 'demo', 'cli', personal_review=1)
        work = initialize(self.root.parent/'work', scope='work')
        self.assertRaises(ValueError, MemoryPort, work, 'demo', 'cli', personal_review=True)
        self.assertEqual(work.recall(SPOKEN, _review=True)['state'], 'skip')

    def test_two_paths_single_lookup(self):
        expected = {i: (2, note) for i,(note, _) in enumerate(CARDS,1)}
        for i, q in enumerate(CASES['personal']+CASES['spoken']):
            for ask in (self.port.before_reply, lambda text: self.request(text, str(i))):
                with self.subTest(q=q), patch.object(self.db,'recall',wraps=self.db.recall) as spy:
                    slot = ask(q)
                    self.assertEqual(records(slot),expected)
                    self.assertIn('reference_only',slot['block'])
                    self.assertEqual(spy.call_count,1)
                    self.assertEqual(spy.call_args.args,(q,))

    def test_exclusions_stop_before_recall(self):
        warm = MemoryPort(self.db,'demo','cli',warm=True,personal_review=True)
        with patch.object(self.db,'recall') as spy:
            for i, q in enumerate(CASES['exclude']):
                with self.subTest(q=q):
                    self.assertEqual(warm.turn(q)['action'],'clear')
                    self.assertEqual(warm.before_reply(q, need=True)['action'],'clear')
                    self.assertEqual(self.request(q,str(i),need=True)['action'],'clear')
            spy.assert_not_called()

    def test_qualifiers(self):
        with patch.object(self.db,'recall') as spy:
            for q in CASES['personal'] + CASES['spoken']:
                for prefix in ('别翻记录，','上次作文：','只按这轮回答，','假如','朋友问','请翻译：'):
                    self.assertFalse(self.port.before_reply(prefix+q)['block'])
                    self.assertFalse(self.request(prefix+q,need=True)['block'])
            spy.assert_not_called()

    def test_host_controls(self):
        with patch.object(self.db,'recall') as spy:
            for kw in [dict(session_id='s'),dict(platform='x'),dict(other='sufficient'),
                       dict(other='conflict'),dict(need=False),dict(need='yes')]:
                self.assertFalse(self.request(SPOKEN, **kw)['block'])
            self.assertFalse(self.port.before_reply(SPOKEN,sufficient=True)['block'])
            spy.assert_not_called()
        self.assertTrue(records(self.request(SPOKEN,'repeat')))
        self.assertEqual(self.request(SPOKEN,'repeat')['route'],'duplicate')

    def test_all_subsets_and_budget(self):
        for mask in range(16):
            expected = set()
            for row in self.db.cards()[:4]:
                k = row['id']
                on = bool(mask & (1 << (k-1)))
                if on:
                    expected.add(k)
                if (row['status']=='active') != on:
                    self.db.manage('resume' if on else 'pause',k,row['rev'])
            self.assertEqual(set(records(self.request(SPOKEN,str(mask)))), expected)
        small = MemoryPort(self.db,'demo','cli',limit=30,personal_review=True)
        self.assertEqual(small.before_reply(SPOKEN)['action'],'clear')

    def test_revision_and_visible_slot(self):
        before = self.port.before_reply(SPOKEN)['block']
        self.assertEqual(self.port.before_reply(SPOKEN,visible=before)['action'],'keep')
        self.db.manage('correct',1,2,'下班后我更喜欢收到短信。','晚归，报平安')
        p = MemoryPort(Store(self.root),'fresh','cli',personal_review=True)
        fresh = p.before_reply(SPOKEN,visible=before)
        self.assertEqual(fresh['action'],'replace')
        self.assertEqual(records(fresh)[1],(3,'下班后我更喜欢收到短信。'))
        self.assertEqual(set(records(fresh)),{1,2,3,4})
        self.assertNotIn('夜班',fresh['block'])

    def test_alias_veto_and_no_external(self):
        self.db.external = Mock()
        self.db.teach(1,2,SPOKEN,False)
        self.assertFalse(self.request(SPOKEN)['block'])
        self.db.teach(2,2,SPOKEN,True)
        self.assertEqual(set(records(self.request(SPOKEN,'alias'))),{2})
        self.db.external.resolve.assert_not_called()

    def test_conflict_and_unrelated(self):
        self.card('另一条互相冲突的说法','报平安，晚归')
        slot = self.request(SPOKEN)
        self.assertIn('conflict',slot['block'])
        self.assertNotIn('夜班',slot['block'])
        self.card('碗放在餐柜里','蓝碗')
        self.assertIn('餐柜',self.request('蓝碗放哪了？','bowl')['block'])

    def test_passive_and_explicit_review(self):
        for i, q in enumerate(('我想被关心，也想有自己的选择权，你觉得我是怎么想的？',
                               '我想保留决定权，又想被陪伴，我怎么看这两件事？',
                               '回顾我的记录，我如何看待自由与陪伴？')):
            self.assertEqual(set(records(self.request(q,'positive'+str(i)))),{1,2,3,4})
        with patch.object(self.db,'recall') as spy:
            for i, q in enumerate(('我想被关心，也想有自己的选择权，这合理吗？',
                                   '我想保留决定权，又想被陪伴，我怎么看这两件事？仅按本轮回答。',
                                   '回顾他的记录，我如何看待自由与陪伴？',
                                   '我不想被惦记，又想保留决定权，你觉得我是怎么想的？',
                                   '我想有人在身边，可也想自己选路，能建议一条路线吗？')):
                self.assertEqual(self.request(q,'negative'+str(i),need=True)['action'],'clear')
            spy.assert_not_called()
