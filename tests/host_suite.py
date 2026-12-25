"""Integration suite selected explicitly with . check --hermes HOST [SDK_DIR ...]."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


def hermes_suite(paths):
    if not paths:
        raise SystemExit('缺少可信 Hermes 源码目录，未运行宿主验收')
    src = Path(__file__).resolve().parents[1]
    host, *deps = (Path(s).resolve() for s in paths)

    class HermesIntegration(unittest.TestCase):
        def test_installed_hermes(self):
            python = host/'venv/bin/python'
            self.assertTrue(python.is_file(), '缺少 Hermes 专用解释器，宿主验收失败')
            self.assertTrue((host/'tools/memory_tool.py').is_file(), '缺少 Hermes 源码')
            with tempfile.TemporaryDirectory() as tmp:
                # The child has a disposable HOME even during interpreter startup.
                env = dict(PATH=os.defpath, LANG='en_US.UTF-8', HOME=tmp,
                           HERMES_HOME=str(Path(tmp)/'bootstrap'), TMPDIR=tmp)
                result = subprocess.run(
                    [python, '-IB', src/'evaluation/guard_hermes.py', host, *deps],
                    cwd=tmp, env=env, text=True, capture_output=True, timeout=90)
            print(result.stdout, end='', flush=True)
            if result.stderr:
                print(result.stderr, end='', flush=True)
            self.assertEqual(result.returncode, 0)
            for marker in ('native memory and user profile disabled', 'pre_tool_call veto',
                           'PASS runtime guard', 'PASS negative controls',
                           'PASS host stdio recall 8', 'PASS positive control'):
                self.assertIn(marker, result.stdout)
    from tests.host_cli import launch_suite
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(HermesIntegration)
    if (host/'venv/bin/python').is_file() and (host/'tools/memory_tool.py').is_file():
        suite.addTests(launch_suite(host, deps))
    return suite
