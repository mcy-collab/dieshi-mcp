"""Regression cases for the RC24 review. No external actions or model calls."""
from datetime import datetime
import json
import subprocess
import sys
from unittest.mock import patch

from dieshi_trial import MemoryPort, Store, followup
from dieshi_trial.activity import ActivityPort
from dieshi_trial.desk import act
from dieshi_trial.logic import BJ
from dieshi_trial.practice import DECK
from dieshi_trial.rpc import call, tools
from dieshi_trial.setup import SOURCE
from tests.test_rc24 import Pilot


class Review(Pilot):
    def setUp(self):
        super().setUp()
        clock = patch('dieshi_trial.activity._now')
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        self.at(1)
        self.k = self.db.add('一起去放了纸船', '纸船', kind='owner', who='us')['id']
        self.db.manage('approve', self.k, 1)
        self.port = self.open()

    def at(self, day):
        self.clock.return_value = datetime(2026, 1, day, 12, tzinfo=BJ)

    def open(self, labels=('下雨', '落雨')):
        return ActivityPort(Store(self.root), 'trial', cues={('room','boat'):(self.k,2,labels)})

    def cue(self, text='周五公园又下雨了'):
        return self.port.suggest('room', text, permitted=True)

    def queue(self, key='one', cue=None):
        value = self.cue() if cue is None else cue
        self.port.plan(key, value['topic'], action='message', peer='room',
                       reference=value['reference'])

    def test_veto_between_plan_and_reservation(self):
        self.queue()
        self.db.teach(self.k, 2, '周五公园又下雨了', False)
        self.assertEqual(self.cue()['reason'], 'veto')
        self.assertEqual(self.open().attempt('one', permitted=True), 'stale')
        self.queue('two', self.cue('下午落雨了'))
        self.assertEqual(self.port.attempt('two', permitted=True), 'reserved')

    def test_veto_before_plan_not_rebound(self):
        cue = self.cue()
        self.db.teach(self.k, 2, '周五公园又下雨了', False)
        self.queue(cue=cue)
        self.assertEqual(self.port.attempt('one', permitted=True), 'stale')

    def test_changed_rules_and_no_text_in_activity(self):
        self.queue()
        changed = self.open(('看海',))
        self.assertEqual(changed.attempt('one', permitted=True), 'stale')
        with self.db.tx() as c:
            row = dict(c.execute("SELECT * FROM activity").fetchone())
            self.assertIsNone(row['attempted'])
            self.assertNotIn('周五公园', str(row))
            self.assertNotIn('下雨', str(row))
        self.assertEqual(self.open().attempt('one', permitted=True), 'stale')
        self.queue('new')
        self.assertEqual(self.open().attempt('new', permitted=True), 'reserved')

    def test_legacy_references_fail_closed(self):
        self.port.plan('old', 'boat', action='message', peer='room', reference=(self.k,2))
        self.assertEqual(self.port.attempt('old', permitted=True), 'stale')
        self.queue()
        self.assertEqual(self.open().attempt('one', permitted=True), 'reserved')

    def test_pending_incoming_and_outgoing(self):
        previous = self.card('推迟出行', '出发时间')
        following = self.card('后来回家', '回家计划')
        self.queue()
        self.db.link(previous,2,self.k,2)
        self.db.link(self.k,2,following,2)
        self.db.manage('correct',previous,2,'推迟到周六')
        self.db.manage('correct',following,2,'后来去吃饭')
        self.assertEqual(self.cue()['reason'], 'context_required')
        followup.resolve(self.db,self.k,2,following,3,False)
        self.assertEqual(self.cue()['reason'], 'context_required')
        self.assertEqual(self.port.attempt('one',permitted=True),'context_required')
        followup.resolve(self.db,previous,3,self.k,2,True)
        self.assertEqual(self.cue()['reason'], 'context_required')
        self.db.manage('correct',previous,3,'推迟到周日')
        followup.resolve(self.db,previous,4,self.k,2,False)
        self.assertEqual(self.cue()['reason'], 'cue')

    def test_only_outgoing_pending(self):
        other = self.card('后来回家','回家计划')
        self.db.link(self.k,2,other,2)
        self.db.manage('correct',other,2,'去吃饭')
        self.assertEqual(self.cue()['reason'], 'context_required')

    def test_gateway_to_daily_recall(self):
        note, tag, pos, neg = DECK[0]
        k = self.card(note,tag)
        ex = self.db.paraphrase(k,2,pos,neg)['id']
        self.db.manage('approve',ex,1)
        self.db.link(k,2,self.k,2)
        self.db.manage('correct',self.k,2,'后来改为轮流选地点')
        q = '我为什么这么讨厌被安排？'
        for indexed in (True,False):
            self.db.indexed = indexed
            for text in (tag,q):
                r = call(self.db,tools(self.db,False),'recall',dict(query=text))
                self.assertEqual((r['state'],r['decision'],r['facts']),('weak','abstain',[]))
                self.assertFalse(r.get('references'))
                block = MemoryPort(self.db,'new','local').lookup(text)
                self.assertNotIn(note,block)
                self.assertIn('待核',block)
        followup.resolve(self.db,k,2,self.k,3,False)
        self.assertEqual(self.db.recall(q)['references'][0]['note'], note)

    def test_paused_count_no_content(self):
        other = self.card('后来回家','回家计划')
        self.db.link(self.k,2,other,2)
        self.db.manage('correct',other,2,'暂停卡的正文')
        self.db.manage('pause',other,3)
        self.assertEqual(followup.review_queue(self.db),dict(ready=[],paused=1))
        self.assertEqual(act(self.db,dict(op='list'))['paused_links'],1)
        p = subprocess.run([sys.executable,'-I','-S','-B',str(SOURCE),'--root',
                            str(self.root),'pending-links'],capture_output=True,check=True)
        self.assertEqual(json.loads(p.stdout), [])
        self.assertIn('已暂停',p.stderr.decode())
        self.assertNotIn('暂停卡的正文',p.stderr.decode())
        self.db.manage('resume',other,4)
        self.assertEqual(followup.pending(self.db)[0]['dest_rev'],5)
        self.assertEqual(act(self.db,dict(op='list'))['paused_links'],0)

    def test_unresolved_and_late_receipt_outlive_recent_plans(self):
        self.queue()
        self.port.attempt('one',permitted=True)
        self.port.outcome('one','unknown')
        for day in range(2,9):
            self.at(day)
            self.port.plan(str(day),'boat',action='message',peer='room')
            self.assertEqual(self.port.attempt(str(day),permitted=True),'duplicate')
        current = self.open()
        result = current.wake('boat', peer='room')
        self.assertEqual(len(result['recent']),5)
        self.assertEqual(result['unresolved']['event'],'one')
        self.assertIsNone(current.wake('boat',peer='other')['unresolved'])
        current.outcome('one','confirmed',receipt='ok-1')
        result = current.wake('boat',peer='room')
        self.assertIsNone(result['unresolved'])
        self.assertEqual(result['latest_result']['event'],'one')
        self.assertEqual(result['latest_result']['state'],'confirmed')
        self.assertNotIn('ok-1',str(result))

    def test_negations_and_malformed_text(self):
        for text in ('没有落雨','今天并未落雨','看起来可能会下雨','会下雨吗？',
                     '假如下雨','下雨了\n回家','落雨\t了','下雨了\u2028','落雨\r','下雨\x00'):
            self.assertEqual(self.cue(text),{'reason':'skip'},repr(text))
        for text in ('外面落雨了','下雨了。'):
            self.assertEqual(self.cue(text)['reason'],'cue')

    def test_veto_and_no_reference_do_not_disable_plain_messages(self):
        self.db.teach(self.k,2,'周五公园又下雨了',False)
        self.port.plan('normal','other',action='message',peer='room')
        self.assertEqual(self.port.attempt('normal',permitted=True),'reserved')
        self.assertEqual(self.open().wake('other',peer='room')['unresolved']['event'],'normal')
        self.port.outcome('normal','failed',receipt='failed-1')
        self.assertEqual(self.open().wake('other',peer='room')['latest_result']['state'],'failed')

    def test_work_references_hold_without_exposing_ids(self):
        from dieshi_trial.store import initialize
        db = initialize(self.root.parent/'work', scope='work')
        for label in ('年度计划','进度变更'):
            k = db.add('示例'+label,label)['id']
            db.manage('approve',k,1)
        db.link(1,2,2,2)
        q = '沿线找：年度计划'
        before = db.recall(q)
        self.assertTrue(before.get('references'))
        self.assertNotIn('id',before['references'][0])
        db.manage('correct',2,2,'变更后的进度')
        after = db.recall(q)
        self.assertEqual(after['state'],'weak')
        self.assertNotIn('示例年度计划',str(after))
