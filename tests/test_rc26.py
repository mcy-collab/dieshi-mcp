"""Public synthetic regression cases from the independent RC25 review."""
import json
import subprocess
import sys
from datetime import datetime
from unittest.mock import patch

from dieshi_trial import MemoryPort, followup, reading, courses, classroom, crosswalk
from dieshi_trial.activity import ActivityPort
from dieshi_trial.logic import BJ
from dieshi_trial.rpc import tools, call
from dieshi_trial.setup import SOURCE
from tests.test_rc24 import Pilot


class Review26(Pilot):
    def suspend(self, k, reverse=False):
        other = self.card('最初记录', '另一个主题')
        src, dest = (other, k) if reverse else (k, other)
        self.db.link(src, 2, dest, 2)
        self.db.manage('correct', other, 2, '修订记录')
        return next(r for r in followup.pending(self.db) if r['id']==src and r['dest']==dest)

    def verify(self, k, queries, reverse=False):
        for q in queries:
            self.assertTrue(self.db.recall(q).get('references'), q)
        link = self.suspend(k, reverse)
        for q in queries:
            lesson = {}
            self.assertEqual(self.db.recall(q, _lesson=lesson), followup.hold(), q)
            self.assertEqual(lesson, {})
            if '：' in q:
                prefix, query = q.split('：', 1)
                area = {'找方法':'方法','练习题':'练习'}.get(prefix,prefix.removeprefix('查'))
                self.assertEqual(call(self.db, tools(self.db, False),'recall',
                                      dict(query=query,area=area)), followup.hold())
        followup.resolve(self.db, link['id'],link['rev'],link['dest'],link['dest_rev'],False)
        for q in queries:
            self.assertTrue(self.db.recall(q).get('references'), q)

    def test_special(self):
        for lane, text, tag, query in [
                ('story','纸船漂在水里','纸船','查作品：纸船'),
                ('study','剪纸需要耐心','剪纸','查资料：剪纸'),
                ('event','09:00 出发','出发','查事件：2030-04-02 出发 最早')]:
            k=self.db.add(text,tag,lane=lane,origin='样本 v1',kind='owner',
                          on_day='2030-04-02' if lane=='event' else '')['id']
            self.db.manage('approve',k,1)
            self.verify(k,[query],lane=='story')

    def test_lenses(self):
        k=self.db.add('夜班养猫','夜班',lenses='身体,日常',kind='owner')['id']
        self.db.manage('approve',k,1)
        self.verify(k,['查交叉：身体+日常'])

    def test_reading(self):
        k=reading.ingest(self.db,'蓝晒纸曝光后用清水漂洗。','练习 v1')['pending'][0]
        self.db.manage('approve',k,1)
        self.verify(k,['查文档：蓝晒纸漂洗','如何给蓝晒纸做漂洗？'])

    def test_shelf_exercise_and_implicit(self):
        k=courses.enroll(self.db,classroom.samples())[0]['id']
        self.db.manage('approve',k,1)
        self.verify(k,['查书架：红线跨屏','练习题：红线跨屏','怎样让红线跨屏继续画？'])

    def test_transfer_child_and_parent(self):
        child=crosswalk.ready(self.db)[0]
        q='如何把实验台换了原点后同一个点的位置算出，只有平移？'
        for k in (1,child):
            self.verify(k,['找方法：'+q,q,'查书架：红线跨屏'])

    def test_literal_and_identifier(self):
        k=self.card('风铃编号为七号。','风铃编号')
        self.suspend(k,True)
        for literal in (True,False):
            self.assertEqual(self.db.recall('风铃编号',literal=literal),followup.hold())

    def test_receipt(self):
        for name, args in [('observe',dict(text='我喜欢红色。')),
                           ('propose',dict(note='纸船停靠在桥下',tags='纸船'))]:
            submit=lambda:call(self.db,tools(self.db,True),name,args)
            k=submit()['id']
            self.db.manage('approve',k,1)
            self.assertEqual(submit(),dict(status='unchanged'))
            self.db.manage('pause',k,2)
            self.assertEqual(submit(),dict(status='unchanged'))

    def test_capture_preserves_evidence(self):
        self.card('红色是喜欢的颜色。','红色')
        p=MemoryPort(self.db,'s','test',capture=True)
        for fail in (False,True):
            with patch.object(self.db,'observe',side_effect=ValueError if fail else self.db.observe):
                self.assertIn('红色是喜欢的颜色',p.turn('我喜欢红色。')['block'])
        self.assertTrue(any(r['status']=='pending' for r in self.db.cards()))

    def test_changed_preference(self):
        self.card('我讨厌下雨。','下雨')
        for q in ('我不讨厌下雨了','我不再讨厌下雨','我没那么讨厌下雨'):
            r=self.db.recall(q)
            self.assertEqual((r['decision'],r['facts']),('abstain',[]))
        self.assertTrue(self.db.recall('我讨厌下雨')['facts'])

    def test_negative_record(self):
        self.card('我不喜欢草莓。','草莓')
        self.assertTrue(self.db.recall('我不喜欢草莓。')['facts'])
        self.assertFalse(self.db.recall('我喜欢草莓。')['facts'])

    def test_tone(self):
        k=self.db.add('轻松一点','语气',kind='owner',topic='tone')['id']
        self.db.manage('approve',k,1)
        for i in range(6):self.db.event('s',str(i))
        for q in ('今天天气怎么样','帮我看看这个函数','继续吧'):
            self.assertNotIn('tone',self.db.recall(q,session='s',warm=True))
        self.assertIn('tone',self.db.recall('陪我聊聊吧',session='s',warm=True))

    @patch('dieshi_trial.activity._now',return_value=datetime(2030,1,1,12,tzinfo=BJ))
    def test_cues(self, clock):
        k=self.db.add('一起去放纸船','纸船',kind='owner',who='us')['id']
        self.db.manage('approve',k,1)
        def port(words):
            return ActivityPort(self.db,'test',cues={('room','boat'):(k,2,words)})
        p=port(('下雨','落雨'))
        for q in ('特别想你，下雨了','不管怎样，下雨了','没关系，下雨了','无聊的下雨天'):
            cue=p.suggest('room',q,permitted=True)
            self.assertEqual(cue['reason'],'cue',q)
        for q in ('特别想你，没有下雨','没关系，别提下雨','无聊，可能下雨'):
            self.assertEqual(p.suggest('room',q,permitted=True)['reason'],'skip')
        p.plan('m','boat',action='message',peer='room',reference=cue['reference'])
        self.assertEqual(port(('落雨','下雨')).attempt('m',permitted=True),'reserved')

    def test_summary(self):
        k=self.card('暂停的内容','示例')
        self.suspend(k)
        self.db.manage('pause',k,2)
        result=subprocess.check_output([sys.executable,'-I','-S','-B',str(SOURCE),
                                        '--root',str(self.root),'pending-links','--summary'])
        self.assertEqual(json.loads(result),dict(ready=[],paused=1))

    def test_long_query(self):
        self.card('书签夹在书里','书签')
        q='关于周末安排和天气还有出行计划'*10+'书签'
        fast=self.db.recall(q)
        self.db.indexed=False
        self.assertTrue(fast['facts'])
        self.assertEqual(fast,self.db.recall(q))

    def test_where_gate(self):
        self.card('车票夹在地图里。','车票')
        p=MemoryPort(self.db,'s','test')
        self.assertIn('地图',p.before_reply('车票放哪了？')['block'])
        for options in (dict(need=False),dict(sufficient=True)):
            self.assertEqual(p.before_reply('车票放哪了？',**options)['action'],'clear')
        self.assertEqual(p.before_reply('别查车票放哪了？')['action'],'clear')

    def test_external_eval(self):
        from dieshi_trial.bench import holdout
        report=holdout([['画册装订',3],['紫色玻璃球',0]])
        self.assertNotIn('玻璃球',str(report))
        self.assertEqual(set(report['modes']),{'classic','lexical','full'})
        for score in report['modes'].values():
            self.assertEqual(score['correct'],2)
        for invalid in ([],[['问句',True]],[['错题',999]]):
            self.assertRaises(ValueError,holdout,invalid)
