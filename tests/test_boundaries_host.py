"""No outside services or live configuration. All facts and host tools are synthetic."""
from pathlib import Path
import json
import subprocess
import sys
import os
from unittest.mock import Mock, patch

from dieshi_trial import MemoryPort
from dieshi_trial.doctor import diagnose
from dieshi_trial.external import ReferenceGroup
from dieshi_trial.readonly import (PLUGIN, config_for, create, inspect_channels, require_runtime,
                                   inspect_profile)
from dieshi_trial.readonly_hook import ALLOWED, guard, register
from dieshi_trial.rpc import tools, call
from dieshi_trial.setup import SOURCE
from tests.test_rc24 import Pilot


class Boundary(Pilot):
    def setUp(self):
        super().setUp()
        self.profile = self.root.parent/'guard'

    def test_native_targets_and_missing_flags(self):
        cfg = config_for(self.root)
        self.assertFalse(inspect_channels(cfg, list(ALLOWED)))
        for key in ('memory_enabled', 'user_profile_enabled'):
            for value in (True, None, 0, 'false'):
                bad = dict(cfg, memory={**cfg['memory'], key:value})
                self.assertIn(key, inspect_channels(bad, list(ALLOWED)))
        self.assertIn('host_unknown', inspect_channels(None))
        self.assertIn('tools_unverified', inspect_channels(cfg))
        self.assertFalse(diagnose(root=self.root)['global_readonly'])

    def test_other_provider_and_inventory(self):
        cfg = config_for(self.root)
        for names in ([], ['memory'], list(ALLOWED)*2, [*ALLOWED,'terminal'], [None]):
            self.assertTrue(inspect_channels(cfg, names))
        cfg['memory']['provider']='private-engine'
        cfg['mcp_servers']['other'] = dict(secret='do-not-log')
        result = inspect_channels(cfg, list(ALLOWED))
        self.assertEqual(result, ['external_provider', 'mcp_inventory'])
        self.assertNotIn('private-engine',str(result))

    def test_runtime_rejects_missing_hook_or_wrong_server(self):
        create(self.root, self.profile)
        env = patch.dict(os.environ, HERMES_HOME=str(self.profile))
        env.start()
        self.addCleanup(env.stop)
        def probe(name,args):
            d = guard(name) or {}
            return d.get('action'), d.get('message')
        cfg = config_for(self.root)
        def verify(fn):
            require_runtime(self.root, cfg, list(ALLOWED), fn)
        verify(probe)
        self.assertRaises(RuntimeError, verify, lambda *args: (None, None))
        cfg['mcp_servers']['dieshi']['args'].append('--candidates')
        self.assertRaises(RuntimeError, verify, probe)

    def test_inventory_cli(self):
        cmd = [sys.executable,'-ISB',str(SOURCE),'doctor','--root',str(self.root),
               '--inventory-stdin']
        item = dict(config=config_for(self.root),tools=list(ALLOWED))
        good = subprocess.run(cmd,input=json.dumps(item).encode(),capture_output=True)
        self.assertEqual(good.returncode,0)
        self.assertFalse(json.loads(good.stdout)['global_readonly'])
        item['tools'].append('private-name')
        for data in (json.dumps(item).encode(),b'{}',b'{"config":{},"config":{}}',b'x'*65537):
            bad = subprocess.run(cmd,input=data,capture_output=True)
            self.assertNotEqual(bad.returncode,0)
            self.assertFalse(json.loads(bad.stdout)['ready'])
            self.assertNotIn(b'private-name',bad.stdout+bad.stderr)

    def test_fresh_only(self):
        create(self.root, self.profile)
        self.assertFalse(inspect_profile(self.root, self.profile)['runtime_verified'])
        self.assertRaises(FileExistsError, create, self.root, self.profile)
        for p in (self.root/'bad', self.profile.parent/'default', Path('relative')):
            self.assertRaises(ValueError, create, self.root, p)
        alias = self.profile.parent/'link'
        alias.symlink_to(self.profile)
        self.assertRaises(ValueError, inspect_profile, self.root, alias)

    def test_drift(self):
        create(self.root, self.profile)
        for name in ('config.yaml', PLUGIN/'__init__.py', PLUGIN/'plugin.yaml'):
            f = self.profile/name
            old = f.read_bytes()
            f.write_bytes(old+b' ')
            self.assertRaises(ValueError, inspect_profile, self.root, self.profile)
            f.write_bytes(old)
        (self.profile/'.env').touch()
        self.assertRaises(ValueError, inspect_profile, self.root, self.profile)

    def test_cli_no_merge(self):
        cmd = [sys.executable,'-ISB',str(SOURCE),'readonly','create','--profile',
               str(self.profile),'--root',str(self.root)]
        self.assertTrue(json.loads(subprocess.check_output(cmd))['template_matches'])
        cfg = json.loads((self.profile/'config.yaml').read_text())
        self.assertNotIn('--candidates',cfg['mcp_servers']['dieshi']['args'])
        self.assertEqual(cfg['platform_toolsets']['cli'],['mcp-dieshi'])
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)

    def test_veto_all_writes_and_unknown(self):
        ctx = Mock()
        register(ctx)
        ctx.register_hook.assert_called_once_with('pre_tool_call', guard)
        for name in (None, [], 'memory','write_file','patch','execute_code','terminal',
                     'delegate_task','mcp__dieshi__propose','mcp__dieshi__recall_extra',
                     'mcp__other__remember', 'unknown', 'tool_search'):
            for action in ('add','patch','remove','batch'):
                result = guard(tool_name=name, args={'action':action,'content':'private'},
                               task_id='unknown',session_id=None)
                self.assertEqual(result['action'],'block')
                self.assertNotIn('private',str(result))
        for name in ALLOWED:
            self.assertIsNone(guard(tool_name=name))

    def test_windchime(self):
        self.card('风铃编号为八号。','风铃编号')
        read = tools(self.db,False)
        self.assertIn('不得改存', read[1]['description'])
        self.assertRaises(ValueError, call, self.db, read, 'propose',
                          dict(note='风铃编号为九号。',tags='风铃编号'))
        self.assertEqual(guard('memory')['action'],'block')
        self.assertIn('八号',str(call(self.db,read,'recall',dict(query='风铃编号'))))
        self.assertNotIn('九号',str(self.db.cards()))
        self.assertEqual(call(self.db,tools(self.db,True),'propose',
                         dict(note='风铃编号为九号。',tags='风铃编号'))['status'],'pending')


class Mirrors(Pilot):
    def setUp(self):
        super().setUp()
        self.a = Mock()
        self.b = Mock()
        self.note = '风铃编号为八号。'
        self.a.fetch.return_value = self.b.fetch.return_value = ('1',self.note)

    def bind(self, *, shared=False, second=None):
        if second:
            self.b.fetch.return_value = ('1',second)
        self.group = ReferenceGroup(self.db, {'main':self.a,'copy':self.b}, origins={
            (n,'private-key','1'):('origin' if shared else n) for n in ('main','copy')})
        self.rows = []
        for n in ('main','copy'):
            idx = self.group.index(n)
            k, = idx.stage([('private-key','风铃编号')])
            idx.review(k,1,'approve')
            self.rows.append((idx,k))
        self.a.reset_mock()
        self.b.reset_mock()

    def test_one_reference_no_confidence_gain(self):
        self.bind()
        result = self.db.recall('风铃编号')
        self.assertTrue(result['duplicate_evidence'])
        self.assertEqual(result['facts'],[])
        self.assertEqual(result['decision'],'reference_only')
        self.assertEqual(len(result['references']),1)
        self.assertEqual(str(result).count(self.note),1)
        self.assertNotIn('private-key',str(result))
        self.assertNotIn(self.note.encode(), self.db.path.read_bytes())

    def test_local_copy_only_once(self):
        self.card(self.note,'风铃编号')
        self.bind()
        result = self.db.recall('风铃编号')
        self.assertEqual(result['state'],'hit')
        self.assertTrue(result['duplicate_evidence'])
        self.assertEqual(str(result).count(self.note),1)

    def test_same_root_rephrased_not_corroboration(self):
        self.bind(shared=True,second='那只风铃是八号。')
        result = self.db.recall('风铃编号')
        self.assertIn('同源',result['hint'])
        self.assertEqual(result['decision'],'abstain')
        self.a.fetch.assert_not_called()
        self.b.fetch.assert_not_called()

    def test_collision_never_votes(self):
        self.bind(second='风铃编号为九号。')
        self.card(self.note,'风铃编号')
        block = MemoryPort(self.db,'s','cli').lookup('风铃编号')
        self.assertIn('conflict',block)
        self.assertNotIn('八号',block)
        self.assertNotIn('九号',block)
        self.a.fetch.assert_not_called()
        self.b.fetch.assert_not_called()

    def test_changed_mirror_same_version(self):
        self.bind()
        self.b.fetch.return_value = ('1','风铃编号为九号。')
        self.assertEqual(self.db.recall('风铃编号')['decision'],'abstain')
        self.b.fetch.side_effect = RuntimeError('private')
        result = self.db.recall('风铃编号')
        self.assertNotIn('private',str(result))
        self.assertNotIn('八号',str(result))

    def test_revoke_during_read(self):
        self.bind()
        self.card(self.note,'风铃编号')
        idx,k = self.rows[0]
        def withdraw(*a):
            idx.review(k,2,'pause')
            return '1',self.note
        self.b.fetch.side_effect = withdraw
        self.assertEqual(self.db.recall('风铃编号')['state'],'skip')

    def test_decline_and_pause(self):
        self.bind()
        self.assertEqual(self.db.recall('不要查风铃编号')['state'],'skip')
        self.a.fetch.assert_not_called()
        self.b.fetch.assert_not_called()
        idx,k = self.rows[1]
        idx.review(k,2,'pause')
        self.assertNotIn('duplicate_evidence',self.db.recall('风铃编号'))
        self.b.fetch.assert_not_called()

    def test_invalid_binding_preserves_old(self):
        self.bind()
        self.assertRaises(ValueError,ReferenceGroup,self.db,{'first':self.a,'invalid name':self.b})
        self.assertIs(self.db.external,self.group)
        self.assertRaises(ValueError,ReferenceGroup,self.db,{'first':self.a},
                          origins={('other','key','1'):'same'})
