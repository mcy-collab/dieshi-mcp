"""Negative controls for CC review. No live profile, identity or provider."""
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from dieshi_trial.readonly import (PLUGIN, config_for, create, inspect_channels,
                                   inspect_profile, require_runtime)
from dieshi_trial.readonly_hook import ALLOWED, guard
from tests.test_rc24 import Pilot


def probe(name, args):
    response = guard(name) or {}
    return response.get('action'), response.get('message')


class ProfileDrift(Pilot):
    def setUp(self):
        super().setUp()
        self.p = self.root.parent/'guard'
        create(self.root, self.p)
        self.cfg = config_for(self.root)
        env = patch.dict(os.environ, HERMES_HOME=str(self.p))
        env.start()
        self.addCleanup(env.stop)

    def verify(self, fn=probe):
        require_runtime(self.root, self.cfg, list(ALLOWED), fn)

    def reject(self):
        self.assertRaises(ValueError, inspect_profile, self.root, self.p)
        self.assertRaises(RuntimeError, self.verify)

    def test_exact_directory_modes(self):
        for d in (self.p, self.p/'plugins', self.p/PLUGIN):
            for mode in (0o755, 0o750, 0o711, 0o1700):
                with self.subTest(d=d.name, mode=oct(mode)):
                    d.chmod(mode)
                    self.reject()
                d.chmod(0o700)
        self.verify()

    def test_exact_file_modes(self):
        for f in (self.p/'config.yaml', self.p/PLUGIN/'plugin.yaml', self.p/PLUGIN/'__init__.py'):
            for mode in (0o644, 0o640, 0o700, 0o400):
                with self.subTest(f=f.name, mode=oct(mode)):
                    f.chmod(mode)
                    self.reject()
                f.chmod(0o600)
        self.verify()

    def test_plugin_allowlist(self):
        for rel in ('extra.py', '.hidden', '__pycache__', 'nested', 'alias'):
            f = self.p/PLUGIN/rel
            if rel in ('nested','__pycache__'):
                f.mkdir()
            elif rel == 'alias':
                f.symlink_to('missing')
            else:
                f.touch()
            with self.subTest(extra=rel):
                self.reject()
            f.rmdir() if f.is_dir() else f.unlink()
        self.verify()

    def test_links_even_to_identical_contents(self):
        f = self.p/PLUGIN/'__init__.py'
        other = self.root.parent/'same'
        f.rename(other)
        f.symlink_to(other)
        self.reject()
        f.unlink()
        os.link(other, f)
        self.reject()

    def test_dangling_env(self):
        (self.p/'.env').symlink_to('missing')
        self.reject()

    def test_no_profile_or_wrong_root(self):
        del os.environ['HERMES_HOME']
        self.assertRaises(RuntimeError, self.verify)
        os.environ['HERMES_HOME'] = str(self.root.parent/'missing')
        self.assertRaises(RuntimeError, self.verify)

    def test_runtime_requires_disk_before_hook(self):
        self.verify()
        (self.p/PLUGIN/'__init__.py').write_text('# changed')
        self.assertRaises(RuntimeError, self.verify, lambda *a: self.fail('hook called'))

    def test_runtime_recheck_after_hook(self):
        def changed(name, args):
            (self.p/'config.yaml').chmod(0o644)
            return probe(name, args)
        self.assertRaises(RuntimeError, self.verify, changed)

    def test_effective_toolsets_even_if_advertised_clean(self):
        for key, value in [('agent',{}),('agent',{'disabled_toolsets':[]}),
                           ('agent',{'disabled_toolsets':'memory'}),('agent',None),
                           ('platform_toolsets',{}),('platform_toolsets',None),
                           ('platform_toolsets',{'cli':['mcp-dieshi','terminal']}),
                           ('platform_toolsets',{'cli':['mcp-dieshi'],'other':['memory']})]:
            with self.subTest(key=key, value=value):
                self.cfg = dict(config_for(self.root), **{key:value})
                self.assertTrue(inspect_channels(self.cfg, list(ALLOWED)))
                self.assertRaises(RuntimeError, self.verify)

    def test_missing_provider_or_switched_home(self):
        del self.cfg['memory']['provider']
        self.assertRaises(RuntimeError, self.verify)
        self.cfg = config_for(self.root)
        other = self.root.parent/'other'
        create(self.root, other)
        def switch(name, args):
            os.environ['HERMES_HOME'] = str(other)
            return probe(name, args)
        self.assertRaises(RuntimeError, self.verify, switch)

    def test_required_host_cannot_silently_skip(self):
        source = Path(__file__).resolve().parents[1]
        for extra, message in [([], '缺少可信 Hermes'), ([str(self.p)], '缺少 Hermes 专用解释器')]:
            result = subprocess.run([sys.executable, '-ISB', source, 'check', '--hermes', *extra],
                                    capture_output=True, text=True, timeout=15)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)

    def test_correct_diagnostics_are_not_runtime_admission(self):
        self.assertEqual(inspect_channels(self.cfg, list(ALLOWED)), [])
        self.verify()
        (self.p/PLUGIN/'extra.py').touch()
        self.assertRaises(RuntimeError, self.verify)
