import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from dieshi_trial.gateway import create_app
from dieshi_trial.setup import SOURCE, setup
from dieshi_trial.store import Store


class Installer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / '独立 库'

    def config(self, *extra):
        command = [sys.executable, '-I', '-S', '-B', str(SOURCE), 'setup',
                   '--root', str(self.root), *extra]
        output = subprocess.check_output(command, cwd=self.root.parent)
        config = json.loads(output)['mcpServers']['dieshi']
        return [config['command'], *config['args']]

    def rpc(self, command, name, args):
        rows = [
            dict(id=1, method='initialize', params={'protocolVersion':'2025-06-18'}),
            dict(method='notifications/initialized'),
            dict(id=2, method='tools/list'),
            dict(id=3, method='tools/call', params={'name':name, 'arguments':args})]
        data = ''.join(json.dumps(dict(jsonrpc='2.0', **r)) + '\n' for r in rows)
        out = subprocess.check_output(command, cwd=self.root.parent, input=data.encode(), timeout=12)
        init, listing, reply = [json.loads(line)['result'] for line in out.splitlines()]
        self.assertEqual(init['protocolVersion'], '2025-06-18')
        return [t['name'] for t in listing['tools']], reply

    def test_external_client(self):
        read = self.config()
        self.assertEqual(Store(self.root).cards(), [])
        args = dict(note='风铃编号为七号。', tags='风铃编号')
        names, denied = self.rpc(read, 'propose', args)
        self.assertEqual(names, ['status', 'recall'])
        self.assertTrue(denied['isError'])
        write = self.config('--existing', '--candidates')
        names, proposal = self.rpc(write, 'propose', args)
        self.assertNotIn('approve', names)
        value = json.loads(proposal['content'][0]['text'])
        self.assertEqual(value['status'], 'pending')
        def recalled():
            result = self.rpc(read, 'recall', {'query':'风铃编号'})[1]
            self.assertFalse(result['isError'])
            return result['content'][0]['text']
        self.assertNotIn('七号', recalled())
        Store(self.root).manage('approve', value['id'], value['rev'])
        self.assertIn('七号', recalled())
        with self.assertRaises(FileExistsError):
            setup(self.root)
        self.assertIn('七号', recalled())
        self.root = self.root.parent / 'other'
        read = self.config()
        self.assertNotIn('七号', recalled())

    def test_gateway_uses_empty_store(self):
        setup(self.root)
        env = dict(DIESHI_PRIVATE_PILOT=str(self.root), DIESHI_RESOURCE='https://demo.example/mcp',
                   DIESHI_SUBJECT='test', DIESHI_ISSUER='https://auth.example',
                   DIESHI_INTROSPECTION='https://auth.example/check', DIESHI_INTROSPECTION_BASIC='dGVzdA==')
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(create_app().db.cards(), [])

    def test_reject_unsafe_locations(self):
        for p in (SOURCE / 'data', Path('relative'), self.root / '..'):
            with self.assertRaises(ValueError):
                setup(p)
