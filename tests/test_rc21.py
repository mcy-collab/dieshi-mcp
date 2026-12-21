import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from dieshi_trial import Store, MemoryPort
from dieshi_trial.doctor import diagnose
from dieshi_trial.inbox import queue, approve, interactive
from dieshi_trial.rpc import tools
from dieshi_trial.setup import setup


class Trial(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name).resolve()/'trial'
        setup(self.root)
        self.db = Store(self.root)

    def test_reopen_only_confirmed_same_library(self):
        a = self.db.add('蓝风铃放在二楼。','蓝风铃')
        self.db.add('蓝风铃写着七号。','蓝风铃')
        self.db.manage('approve',a['id'],1)
        old = MemoryPort(self.db,'old','app')
        q = '上次说的蓝风铃放在哪？'
        self.assertIn('二楼',old.before_reply(q)['block'])
        new = MemoryPort(Store(self.root),'new','other',capture=True,warm=True)
        packet = new.before_reply(q)
        self.assertIn('二楼',packet['block'])
        self.assertNotIn('七号',packet['block'])
        self.assertEqual(new.before_reply(q,visible=packet['block'])['action'],'keep')
        second = self.root.parent/'other'
        setup(second)
        self.assertEqual(MemoryPort(Store(second),'new','other').before_reply(q)['action'],'clear')
        self.db.manage('pause',a['id'],2)
        self.assertEqual(new.before_reply(q,visible=packet['block'])['action'],'clear')

    def test_one_lookup_when_needed(self):
        p = MemoryPort(self.db,'s','app',capture=True,metrics=True)
        with patch.object(self.db,'recall',wraps=self.db.recall) as spy:
            for msg,kwargs in [('早安',{}),('上次的花',{ 'sufficient':True}),
                               ('老规矩',{'need':False}),('别查上次的花',{'need':True}),
                               ('不要调用记忆',{'need':True}),('上次\n花',{})]:
                self.assertEqual(p.before_reply(msg,**kwargs)['action'],'clear')
            self.assertEqual(spy.call_count,0)
            p.before_reply('老规矩')
            self.assertEqual(spy.call_count,1)
            p.before_reply('风铃在哪',need=True)
            self.assertEqual(spy.call_count,2)
        self.assertEqual(self.db.cards(),[])

    def test_compare_and_dates(self):
        first=self.db.add('蓝风铃在二楼。','蓝风铃')
        self.db.manage('approve',first['id'],1)
        self.db.add('蓝风铃在二楼','窗台')
        self.db.add('蓝风铃在三楼','蓝风铃')
        self.db.add('旧海报','海报',on_day='2020-01-01')
        self.db.add('语气样例','语气',topic='tone',kind='owner')
        rows=queue(self.db)
        self.assertFalse(any(r['batch'] for r in rows))
        self.assertEqual(sum(first['id'] in r['compare'] for r in rows),2)
        self.assertIn('指定日期已过',str(rows))
        with self.assertRaises(ValueError):approve(self.db,rows)

    def pair(self):
        self.db.add('蓝风铃在二楼','蓝风铃')
        self.db.add('地图在桌上','地图')
        return queue(self.db)

    def test_approval(self):
        rows=self.pair()
        with self.assertRaises(ValueError):approve(self.db,[rows[0]]*2)
        approve(self.db,rows)
        self.assertEqual(queue(self.db),[])
        self.assertEqual(self.db.status()['counts'],{'active':2})
        self.assertEqual(sum(r['verb']=='approve' for r in self.db.history()),2)
        for writing in (True,False):
            self.assertFalse({'approve','inbox','review-batch'} & {t['name'] for t in tools(self.db,writing)})

    def test_stale_selection(self):
        rows=self.pair()
        self.db.add('地图在门口','地图')
        with self.assertRaises(ValueError):approve(self.db,rows)
        self.assertEqual(self.db.status()['counts'],{'pending':3})

    def test_rollback(self):
        rows=self.pair()
        original=self.db._manage
        def fail(c,op,k,rev):
            if k==rows[-1]['id']:raise RuntimeError('synthetic')
            return original(c,op,k,rev)
        with patch.object(self.db,'_manage',side_effect=fail):
            with self.assertRaises(RuntimeError):approve(self.db,rows)
        self.assertEqual(self.db.status()['counts'],{'pending':2})
        self.assertFalse(any(r['verb']=='approve' for r in self.db.history()))

    def test_interactive_confirmation(self):
        rows=self.pair()
        ids=' '.join(str(r['id']) for r in rows)
        with patch('sys.stdin.isatty',return_value=True), patch('sys.stdout.isatty',return_value=True), patch('builtins.print'):
            with patch('builtins.input',side_effect=[ids,'']):
                self.assertEqual(interactive(self.db),[])
            self.assertEqual(len(queue(self.db)),2)
            with patch('builtins.input',side_effect=[ids,'确认批准']):
                self.assertEqual(len(interactive(self.db)),2)

    def test_doctor(self):
        self.assertTrue(diagnose(root=self.root)['ready'])
        absent=self.root.parent/'absent'
        self.assertFalse(diagnose(root=absent)['ready'])
        self.assertFalse(absent.exists())
        env=dict(DIESHI_PRIVATE_PILOT=str(self.root),DIESHI_SUBJECT='demo',
                 DIESHI_RESOURCE='https://trial.example/mcp',DIESHI_ISSUER='https://auth.example',
                 DIESHI_INTROSPECTION='https://auth.example/check',DIESHI_INTROSPECTION_BASIC='dGVzdA==')
        with patch.dict(os.environ,{},clear=True):
            self.assertEqual(len(diagnose(True)['missing']),6)
            os.environ.update(env)
            with patch('http.client.HTTPSConnection',side_effect=AssertionError):
                report=diagnose(True)
                self.assertTrue(report['ready'])
                self.assertFalse(report['network_tested'])
                self.assertNotIn('dGVzdA==',json.dumps(report))
                os.environ['DIESHI_RESOURCE']='invalid'
                self.assertFalse(diagnose(True)['ready'])

    def test_structured_lookup(self):
        from dieshi_trial.rpc import call, AREAS
        defs=tools(self.db,False)
        desc=next(t for t in defs if t['name']=='recall')['description']
        self.assertLess(len(desc),200)
        for area,prefix in AREAS.items():
            with self.subTest(area=area):
                q={'事件':'昨天 曲目 最早','交叉':'语言+关系'}.get(area,'蓝风铃')
                self.assertEqual(call(self.db,defs,'recall',dict(query=q,area=area)),
                                 call(self.db,defs,'recall',dict(query=prefix+q)))
        for args in [dict(query='蓝风铃',area='无效'),dict(query='查资料：今天',area='事件')]:
            with self.assertRaises(ValueError):call(self.db,defs,'recall',args)

    def test_versions(self):
        from dieshi_trial.version import RELEASE,DB_FORMAT
        status=self.db.status()
        self.assertEqual(status['release'],RELEASE)
        self.assertEqual(status['version'],status['db_format'])
        self.assertEqual(status['db_format'],DB_FORMAT)
        self.assertIn('version: '+RELEASE,(Path(__file__).resolve().parents[1]/'dieshi_trial/plugin.yaml').read_text())
