"""Only isolated, synthetic stores. No provider, real message or timer."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dieshi_trial import Store, MemoryPort, followup
from dieshi_trial.desk import act
from dieshi_trial.activity import ActivityPort
from dieshi_trial.logic import BJ
from dieshi_trial.setup import setup
from dieshi_trial.store import initialize


class Pilot(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / 'pilot'
        setup(self.root)
        self.db = Store(self.root)

    def card(self, note, tag):
        k = self.db.add(note, tag)['id']
        self.db.manage('approve', k, 1)
        return k


class Continuity(Pilot):
    def setUp(self):
        super().setUp()
        self.card('因雨天计划争执', '雨天计划')
        self.card('后来两人已经和好', '后来和好')
        self.card('约定出行先商量', '出行商量')
        self.db.link(1, 2, 2, 2)
        self.db.link(2, 2, 3, 2)
        self.assertEqual(len(self.db.recall('雨天计划')['facts']), 3)
        self.db.manage('correct', 2, 2, '第二天两人已经和好')

    def test_owner_reconnects_both_edges(self):
        db = Store(self.root)
        result = db.recall('雨天计划')
        self.assertEqual((result['state'], result['facts']), ('weak', []))
        self.assertNotIn('争执', MemoryPort(db, 'second', 'demo').lookup('雨天计划'))
        links = act(db, {'op': 'list'})['repairs']
        self.assertEqual(len(links), 2)
        for i, row in enumerate(links):
            self.assertNotIn('后来两人', str(row))
            act(db, dict(row, op='keep-link'))
            if not i:
                self.assertEqual(db.recall('雨天计划')['facts'], [])
        facts = Store(self.root).recall('雨天计划')['facts']
        self.assertEqual([f['note'] for f in facts],
                         ['因雨天计划争执', '第二天两人已经和好', '约定出行先商量'])
        self.assertEqual(followup.pending(db), [])
        with self.assertRaises(ValueError):
            act(db, dict(links[0], op='keep-link'))

    def test_stale_review_and_reject(self):
        old = followup.pending(self.db)[0]
        self.db.manage('evolve', 2, 3, '后来只在讨论时间')
        with self.assertRaises(ValueError):
            act(self.db, dict(old, op='keep-link'))
        self.assertEqual(len(followup.pending(self.db)), 2)
        act(self.db, dict(followup.pending(self.db)[0], op='drop-link'))
        self.assertEqual(len(self.db.recall('雨天计划')['facts']), 1)
        self.assertEqual(self.db.revisions(2)[0]['rev'], 3)

    def test_pause_resume_and_remove(self):
        self.db.manage('pause', 2, 3)
        self.assertFalse(followup.pending(self.db))
        with self.assertRaises(ValueError):
            followup.resolve(self.db, 1, 2, 2, 4, True)
        self.db.manage('resume', 2, 4)
        self.assertEqual(len(followup.pending(self.db)), 2)
        self.db.manage('remove', 2, 5)
        self.assertFalse(followup.pending(self.db))
        self.assertEqual(len(self.db.recall('雨天计划')['facts']), 1)

    def test_link_does_not_hide_conflict(self):
        k = self.card('一直没有争执', '雨天计划')
        # A distinct starting tag leads to two contradictory records.
        self.db.link(3, 2, 1, 2)
        self.db.link(3, 2, k, 2)
        for indexed in (True, False):
            self.db.indexed = indexed
            result = self.db.recall('出行商量')
            self.assertEqual((result['state'], result['facts']), ('conflict', []))

    def test_manual_link_after_correction(self):
        self.db.link(1, 2, 2, 3)
        self.db.link(2, 3, 3, 2)
        self.assertFalse(followup.pending(self.db))
        self.assertEqual(len(self.db.recall('雨天计划')['facts']), 3)


class Activity(Pilot):
    def setUp(self):
        super().setUp()
        clock = patch('dieshi_trial.activity._now')
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.at(8)
        self.a = ActivityPort(self.db, 'blue')

    def at(self, hour, day=1):
        self.clock.return_value = datetime(2026, 1, day, hour, tzinfo=BJ)

    def message(self, event, topic='rain', peer='room'):
        self.a.plan(event, topic, action='message', peer=peer)
        return self.a.attempt(event, permitted=True)

    def test_denial_quiet_and_limit(self):
        self.at(22)
        self.assertEqual(self.message('one'), 'quiet')
        self.at(7)
        self.assertEqual(self.message('one'), 'quiet')
        self.at(8)
        self.assertEqual(self.a.attempt('one', permitted=False), 'denied')
        self.assertEqual(self.message('one'), 'reserved')
        self.assertEqual(self.message('two', 'sun'), 'limit')
        self.assertEqual(self.message('three', peer='other'), 'reserved')
        self.assertEqual(len(self.a.wake('rain', peer='other')['recent']), 1)
        self.assertFalse(self.a.wake('rain')['recent'])

    def test_simultaneous_wakes(self):
        self.a = ActivityPort(self.db, 'blue', daily=5)
        with ThreadPoolExecutor(max_workers=4) as pool:
            states = list(pool.map(self.message, ['a', 'b', 'c', 'd']))
        self.assertCountEqual(states, ['reserved'] + ['duplicate']*3)

    def test_crash_timeout_late_receipt(self):
        self.assertEqual(self.message('a'), 'reserved')
        self.at(9, 2)
        self.a = ActivityPort(Store(self.root), 'blue')
        self.assertEqual(self.message('b'), 'duplicate')
        self.a.outcome('a', 'unknown')
        self.assertEqual(self.message('b'), 'duplicate')
        for _ in range(2):
            self.a.outcome('a', 'confirmed', receipt='host-1')
        self.assertEqual(self.message('b'), 'duplicate')
        self.assertEqual(self.message('c', 'sun'), 'limit')
        self.at(8, 3)
        self.assertEqual(self.message('d'), 'reserved')
        with self.assertRaises(ValueError):
            self.a.outcome('d', 'confirmed', receipt='host-1')
        with self.assertRaises(ValueError):
            self.a.outcome('a', 'failed', receipt='host-2')

    def test_no_self_certification(self):
        self.a.plan('a', 'rain', action='read')
        with self.assertRaises(ValueError):
            self.a.outcome('a', 'confirmed', receipt='host-1')
        with self.assertRaises(ValueError):
            self.a.plan('a', 'sun', action='visit')
        self.a.attempt('a', permitted=True)
        with self.assertRaises(ValueError):
            self.a.outcome('a', 'confirmed')
        self.a.outcome('a', 'failed', receipt='host-2')
        with self.assertRaises(ValueError):
            self.a.reflect('a', '雨势大', model='v1', source='self', stage='tentative')
        self.assertEqual(self.a.wake('rain')['recent'][0]['state'], 'failed')

    def test_view_revision_not_fact(self):
        self.card('蓝风铃放在窗台', '蓝风铃')
        self.a.plan('a', 'game', action='visit')
        self.a.attempt('a', permitted=True)
        self.a.outcome('a', 'confirmed', receipt='host-1')
        self.a.reflect('a', '也许我喜欢竞争', model='v1', source='self', stage='tentative')
        opts = dict(model='v2', source='mixed', stage='considered', previous=1)
        with self.assertRaises(ValueError):
            self.a.reflect('a', '喜欢合作', **opts)
        self.a.reflect('a', '喜欢合作', reason='换队后仍然开心', **opts)
        with self.assertRaises(ValueError):
            self.a.reflect('a', '旧版本', reason='复测', **opts)
        a = ActivityPort(Store(self.root), 'blue')
        self.assertEqual([r['model'] for r in a.views('a', history=True)], ['v2','v1'])
        self.assertEqual(a.views('a')[0]['decision'], 'reference_only')
        self.assertEqual(a.wake('game', query='蓝风铃')['memory']['state'], 'hit')
        self.assertFalse(self.db.recall('喜欢合作')['facts'])
        self.assertEqual(self.db.status()['counts'], {'active': 1})
        a.reflect('a', '保留疑问', previous=2, reason='证据不足', model='v2',
                  source='unsure', stage='withdrawn')
        self.assertFalse(a.views('a'))

    def test_isolation(self):
        for db, agent in [(self.db,'red'), (initialize(self.root.parent/'work', scope='work'),'blue'),
                          (initialize(self.root.parent/'other'),'blue')]:
            with self.assertRaises(ValueError):
                ActivityPort(db, agent)
        with self.assertRaises(ValueError):
            self.a.plan('a', '密码', action='read')
        self.assertEqual(self.a.wake('rain', query='别查雨天')['memory']['state'], 'skip')

    def shared(self):
        k = self.db.add('一起用纸船接屋檐的水', '纸船', kind='owner', who='us')['id']
        self.db.manage('approve', k, 1)
        self.cues = {('room','boat'): (k, 2, ('下雨', '落雨'))}
        return ActivityPort(self.db, 'blue', cues=self.cues)

    def test_suggest_is_not_a_mention(self):
        a = self.shared()
        for _ in range(2):
            cue = a.suggest('room', '今天又下雨了', permitted=True)
            self.assertEqual(cue['reason'], 'cue')
        self.assertFalse(a.wake('boat', peer='room')['recent'])
        a.plan('one', 'boat', action='message', peer='room', reference=cue['reference'])
        self.assertEqual(a.attempt('one', permitted=True), 'reserved')
        a.outcome('one', 'confirmed', receipt='host-1')
        self.at(9, 2)
        b = ActivityPort(Store(self.root), 'blue', cues=self.cues)
        self.assertEqual(b.suggest('room', '落雨了', permitted=True), {'reason':'cooldown'})
        self.assertEqual(self.db.recall('纸船')['state'], 'hit')
        self.at(9, 8)
        self.assertEqual(b.suggest('room', '落雨了', permitted=True)['reason'], 'cue')

    def test_suggest_rechecks_revision_and_privacy(self):
        a = self.shared()
        for text in ['别提下雨的事', '继续工作，下雨了', '假如下雨', '没有下雨']:
            self.assertNotIn('note', a.suggest('room', text, permitted=True))
        self.assertNotIn('note', a.suggest('second', '下雨了', permitted=True))
        self.assertNotIn('note', a.suggest('room', '下雨了', permitted=False))
        self.assertNotIn('note', self.a.suggest('room', '下雨了', permitted=True))
        a.plan('one', 'boat', action='message', peer='room', reference=(1,2))
        self.db.manage('correct', 1, 2, '纸船留在桌上')
        self.assertEqual(a.attempt('one', permitted=True), 'unavailable')
        self.assertNotIn('note', a.suggest('room', '下雨了', permitted=True))

    def test_suggest_conflict_and_veto(self):
        a = self.shared()
        self.db.teach(1, 2, '又下雨了', False)
        self.assertEqual(a.suggest('room', '又下雨了', permitted=True)['reason'], 'veto')
        self.card('纸船在抽屉里', '纸船')
        self.assertEqual(a.suggest('room', '下雨了', permitted=True)['reason'], 'ambiguous')
