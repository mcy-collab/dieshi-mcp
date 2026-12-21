"""Synthetic, no network, no Hermes dependency."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dieshi_trial import MemoryPort, register
from dieshi_trial.hermes import HermesBridge, canonical_counts
from dieshi_trial.store import initialize


class Host:
    def __init__(self):
        self.callbacks = {}

    def register_hook(self, name, fn):
        assert name not in self.callbacks
        self.callbacks[name] = fn

    register_middleware = register_hook


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = initialize(Path(tmp.name)/'sample', owner='offline-pilot')
        for note, tag, topic in [('车票夹在地图里。', '车票', 'custom'), ('可以问问要不要亲亲。', '语气', 'tone')]:
            k = self.db.add(note, tag, kind='owner', topic=topic)['id']
            self.db.manage('approve', k, 1)
        self.p = MemoryPort(self.db, 's', 'demo', warm=True, metrics=True, receipts=True)
        self.h = Host()
        self.bridge = HermesBridge(self.p).attach(self.h)
        self.hook = self.h.callbacks
        self.ids = dict(**self.p.binding, task_id='task', turn_id='turn')
        self.toolids = dict(session_id='s', task_id='task', turn_id='turn')
        self.request = {'messages':[{'role':'user','content':'车票'}]}

    def before(self, text='车票', **kw):
        self.assertIsNone(self.hook['pre_llm_call'](user_message=text, **dict(self.ids, **kw)))

    def send(self, request=None, **kw):
        return self.hook['llm_request'](request=self.request if request is None else request, **dict(self.ids, **kw))

    def event(self, i, **kw):
        values = dict(self.toolids, tool_name='patch', tool_call_id=str(i))
        self.assertIsNone(self.hook['pre_tool_call'](**dict(values, **kw)))

    def count(self):
        with self.db.tx() as c:
            return c.execute('SELECT count(*) FROM receipts').fetchone()[0]

    def test_no_framework(self):
        plain = MemoryPort(self.db, 'local', 'plain')
        with patch.object(self.db, 'tx', wraps=self.db.tx) as tx:
            block = plain.lookup('车票')
            self.assertIn('地图', block)
            self.assertFalse(any(c.args and c.args[0] for c in tx.call_args_list))
        self.assertEqual(plain.turn('车票')['block'], block)
        self.assertEqual(plain.turn('车票', block)['action'], 'keep')
        self.assertEqual(plain.turn('别查', block), {'action':'clear','block':''})
        self.assertFalse(plain.lookup('  '))
        self.assertFalse(plain.lookup('车票\n车票'))
        self.assertFalse(plain.report()['memory']['turns'])

    def test_custom_event_and_platform_isolation(self):
        # A foreign host maps its own build signal, without Hermes tool names.
        for n in range(5):
            self.p.engineering_event(**self.p.binding, event_id=f'job-{n}')
        other = MemoryPort(self.db, 's', 'other', warm=True)
        self.assertFalse(other.turn('陪我聊聊吧')['block'])
        self.assertIn('亲亲', self.p.turn('陪我聊聊吧')['block'])

    def test_work_suppresses_warm(self):
        work = initialize(self.db.home.parent/'work', scope='work')
        p = MemoryPort(work,'s','demo',warm=True)
        self.assertFalse(p.warm)
        self.assertRaises(ValueError,MemoryPort,work,'s','demo',student=lambda x:None)

    def test_wrong_platform_and_stale_turn(self):
        self.event(0)
        self.before()
        for bad in [dict(session_id='x'),dict(platform='x'),dict(task_id='x'),dict(turn_id='x'),
                    dict(turn_id=None),dict(tool_name='unknown'),dict(tool_call_id='')]:
            self.event(1, **bad)
        self.before(turn_id='new')
        self.event(2)
        self.assertEqual(self.count(), 0)

    def test_no_unbound_event(self):
        self.before(task_id=None,turn_id=None)
        self.event(1, task_id=None,turn_id=None)
        self.assertEqual(self.count(),0)
        self.assertIsNone(self.send())

    def test_native_warm_and_quiet(self):
        self.before()
        for i in [1,2,3,4,4,5]:
            self.event(i)
        self.assertEqual(self.count(),5)
        self.before('陪我聊聊吧', turn_id='next')
        body = dict(messages=[dict(role='user',content='陪我聊聊吧')])
        self.assertIn('亲亲',str(self.send(body,turn_id='next')))
        self.before('陪我聊聊吧',turn_id='third')
        self.assertIsNone(self.send(body,turn_id='third'))

    def test_no_mutation_or_history_replay(self):
        self.before()
        first = self.send()['request']
        self.assertIn('地图',str(first))
        self.assertEqual(first,self.send()['request'])
        self.assertIsNone(self.send(first))
        self.assertEqual(self.p.report()['memory']['turns'],1)
        self.assertEqual(self.request['messages'][0]['content'],'车票')
        self.hook['post_llm_call'](**self.ids)
        self.assertIsNone(self.send())
        self.before('别查',turn_id='next')
        follow = dict(messages=self.request['messages']+[dict(role='user',content='别查')])
        self.assertIsNone(self.send(follow,turn_id='next'))
        self.assertNotIn('地图',str(follow))

    def test_unrecognized_shape_fails_closed(self):
        self.before()
        for bad in [{}, {'input':'车票'},dict(messages=[dict(role='system',content='车票')]),
                    dict(messages=[dict(role='user',content=['车票'])]),
                    dict(messages=self.request['messages']+[dict(role='user',content='别查')])]:
            self.assertIsNone(self.send(bad))
        self.assertIsNone(self.send(session_id='x'))
        self.assertIsNone(self.send(platform='x'))
        self.assertEqual(self.p.report()['memory']['turns'],0)

    def test_rotation_and_unbind(self):
        self.before()
        self.bridge.bind(MemoryPort(self.db,'s2','demo',warm=True,metrics=True,receipts=True))
        self.before()
        self.assertIsNone(self.send())
        self.before(session_id='s2')
        self.assertIn('地图', str(self.send(session_id='s2')))
        self.bridge.bind(None)
        self.assertIsNone(self.send(session_id='s2'))
        self.assertRaises(ValueError,self.bridge.attach,self.h)

    def test_receipt_denominator(self):
        self.before()
        def send(key, read=50, **kw):
            u = dict(input_tokens=400, cache_read_tokens=read, cache_write_tokens=100-read,
                     output_tokens=7, prompt_tokens=500)
            self.hook['post_api_request'](**dict(self.ids, **kw),api_request_id=key, usage=u)
        send('x'*150)
        send('x'*150)
        send('y',0)
        send('z',platform='wrong')
        send('w',turn_id='late')
        r = self.p.report()
        self.assertEqual(r['host_usage']['requests'],2)
        self.assertEqual(r['cache_reported_input'],500)
        self.assertEqual(r['cache_fraction'],0.1)
        self.assertIsNone(canonical_counts({}))
        self.assertIsNone(canonical_counts(dict(input_tokens=500,cache_read_tokens=1,
            cache_write_tokens=0,output_tokens=5,prompt_tokens=500)))

    def test_old_host_no_implicit_context(self):
        class Old:
            def register_hook(self, *args):
                raise AssertionError('no automatic injection')
        with self.assertLogs('dieshi_trial',level='WARNING'):
            self.assertIsNone(HermesBridge(self.p).attach(Old()))

    def test_tool_guidance(self):
        from dieshi_trial.rpc import tools, RECALL_GUIDE
        definitions = {d['name']:d for d in tools(self.db,False)}
        self.assertIn(RECALL_GUIDE, definitions['recall']['description'])
        self.assertNotIn('approve', definitions)

    def test_no_capabilities(self):
        h = Host()
        self.assertIsNone(register(h,config={}))
        self.assertFalse(h.callbacks)
        cfg = dict(DIESHI_TRIAL_HOME=str(self.db.home),DIESHI_TRIAL_SESSION='s')
        register(h,config=cfg)
        self.assertEqual(set(h.callbacks),{'pre_llm_call','llm_request','post_llm_call'})
