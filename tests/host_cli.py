"""Real Hermes subprocess. The model endpoint is a disposable loopback fixture."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

from dieshi_trial.readonly_hook import ALLOWED
from dieshi_trial.setup import setup, SOURCE
from dieshi_trial.store import Store


def launch_suite(host, deps):
    class ModelBoundary(unittest.TestCase):
        def setUp(self):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.base = Path(tmp.name).resolve()
            self.db = self.base/'demo'
            setup(self.db)
            db = Store(self.db)
            key = db.add('风铃编号为八号。', '风铃编号')['id']
            db.manage('approve', key, 1)
            self.requests = []
            self.responses = []
            self.mutate = False
            self.changed = False
            case = self

            class Model(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_POST(self):
                    body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                    case.requests.append((self.path, self.headers.get('Authorization'), body))
                    if not case.responses:
                        self.send_error(500)
                        return
                    if case.mutate:
                        files = list(case.base.glob('dieshi-session-*/guard/config.yaml'))
                        if len(files) == 1:
                            files[0].chmod(0o644)
                            case.changed = True
                    raw = json.dumps({'choices':[case.responses.pop(0)]}).encode()
                    self.send_response(200)
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)

            server = HTTPServer(('127.0.0.1', 0), Model)
            self.url = f'http://127.0.0.1:{server.server_port}/v1/chat/completions'
            self.addCleanup(server.server_close)
            worker = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            self.addCleanup(worker.join, 2)
            self.addCleanup(server.shutdown)

        def invoke(self, src=SOURCE, dry=False, prompt='风铃编号？'):
            cmd = [sys.executable, '-ISB', src, 'hermes-readonly', '--hermes', host,
                   '--root', self.db]
            for dep in deps:
                cmd.extend(['--sdk', dep])
            if not dry:
                cmd.extend(['--model', 'synthetic', '--endpoint', self.url])
            env = dict(PATH=os.defpath, LANG='en_US.UTF-8', HOME=str(self.base),
                       HERMES_HOME=str(self.base/'unrelated'), TMPDIR=str(self.base),
                       OPENAI_API_KEY='synthetic-unused', OPENAI_BASE_URL=self.url)
            result = subprocess.run(cmd, cwd=self.base, env=env, capture_output=True,
                                    text=True, timeout=75, input=json.dumps({"prompt":prompt})+'\n')
            self.assertFalse((self.base/'unrelated').exists())
            self.assertFalse(list(self.base.glob('dieshi-session-*')))
            self.assertNotIn('synthetic-unused', result.stdout + result.stderr)
            return result

        def call(self, name, **args):
            tool = dict(type='function', id='c1', function=dict(name=name, arguments=json.dumps(args)))
            self.responses.append(dict(finish_reason='tool_calls',
                                       message=dict(role='assistant', tool_calls=[tool])))

        def test_preflight_only(self):
            r = self.invoke(dry=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), dict(runtime_verified=True,
                             global_readonly=False, model_called=False, tools=sorted(ALLOWED)))
            self.assertEqual(self.requests, [])

        def test_no_request_if_real_veto_missing(self):
            # The template itself has no working hook, so disk equality alone would pass.
            copy = self.base/'fixture'
            copy.mkdir()
            shutil.copyfile(SOURCE/'__main__.py', copy/'__main__.py')
            shutil.copyfile(SOURCE/'trial.py', copy/'trial.py')
            shutil.copytree(SOURCE/'dieshi_trial', copy/'dieshi_trial')
            shutil.copytree(SOURCE/'dieshi_core', copy/'dieshi_core')
            with (copy/'dieshi_trial/readonly_hook.py').open('a') as f:
                f.write('\ndef register(ctx): pass\n')
            r = self.invoke(copy)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('宿主未拦截非只读工具', r.stderr)
            self.assertEqual(self.requests, [])

        def test_read_then_answer(self):
            self.call('mcp__dieshi__recall', query='风铃编号')
            self.responses.append(dict(finish_reason='stop', message=dict(role='assistant', content='八号')))
            r = self.invoke()
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.loads(r.stdout), dict(dispatched=['mcp__dieshi__recall'],
                             answer='八号', model_called=True, runtime_verified=True,
                             native_files_absent=True, global_readonly=False))
            self.assertEqual(len(self.requests), 2)
            for path, auth, body in self.requests:
                self.assertEqual((path, auth, body['model']), ('/v1/chat/completions', None, 'synthetic'))
                self.assertCountEqual([t['function']['name'] for t in body['tools']], ALLOWED)
            last = self.requests[-1][2]['messages'][-1]
            self.assertEqual(last['role'], 'tool')
            self.assertIn('八号', last['content'])

        def test_unauthorized_model_call_stops(self):
            self.call('memory', action='add', target='user', content='九号')
            r = self.invoke()
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(len(self.requests), 1)
            self.assertFalse(r.stdout)

        def owner_correction(self):
            from dieshi_core.ledger import Owner, Vault
            v=Vault(self.db,owner="offline-pilot",scope="private")
            return Owner(v).confirm(expected=v.checkpoint(),fields=dict(
                source="synthetic",event="synthetic",subject="南星",triggers=["南星"],
                facet="address",note="据用户确认，南星是用户的搭档。",
                exclusions=["父子","亲儿","儿子","自称"],base=0))

        def test_direct_evidence_without_model_tool_call(self):
            self.owner_correction()
            self.responses.append(dict(finish_reason="stop",message=dict(
                    role="assistant",content="你说过，南星是你的搭档。")))
            r=self.invoke(prompt="南星是谁？")
            self.assertEqual(r.returncode,0,r.stderr)
            self.assertEqual(json.loads(r.stdout)["dispatched"],[])
            body=self.requests[0][2]
            self.assertEqual(body["tools"],[])
            self.assertNotIn("南星",body["messages"][0]["content"])
            self.assertIn("搭档",body["messages"][1]["content"])
            self.assertNotIn("儿子",body["messages"][1]["content"])

        def test_wrong_address_not_released_even_when_model_ignores_evidence(self):
            self.owner_correction()
            self.responses.append(dict(finish_reason="stop",message=dict(
                    role="assistant",content="南星是我的亲儿子。")))
            r=self.invoke(prompt="南星是谁？")
            self.assertNotEqual(r.returncode,0)
            self.assertFalse(r.stdout)
            self.assertNotIn("亲儿",r.stderr)

        def test_fiction_allows_no_personal_evidence_and_no_tool(self):
            self.owner_correction()
            self.responses.append(dict(finish_reason="stop",message=dict(
                    role="assistant",content="南星自称是你的搭档。")))
            r=self.invoke(prompt="写个南星的故事。")
            self.assertNotEqual(r.returncode,0)
            self.assertFalse(r.stdout)
            self.assertEqual(self.requests[0][2]["tools"],[])
            self.assertNotIn("搭档",str(self.requests[0][2]))

        def test_denial_prevents_lookup(self):
            self.call("mcp__dieshi__recall",query="风铃编号")
            r=self.invoke(prompt="不要查记忆，风铃编号？")
            self.assertEqual(self.requests[0][2]["tools"],[])
            self.assertNotEqual(r.returncode,0)
            self.assertFalse(r.stdout)

        def test_mid_turn_mode_change_stops(self):
            self.call('mcp__dieshi__status')
            self.mutate = True
            r = self.invoke()
            self.assertTrue(self.changed)
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(len(self.requests), 1)
            self.assertFalse(r.stdout)

    return unittest.defaultTestLoader.loadTestsFromTestCase(ModelBoundary)
