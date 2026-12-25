"""Offline Hermes host check. Use its own venv with -IB and a trusted source tree."""
import json
import os
from pathlib import Path
import sys
import tempfile

if not __debug__ or not sys.flags.isolated or not sys.dont_write_bytecode:
    raise RuntimeError('use -IB, without -O')
src = Path(__file__).resolve().parents[1]
host = Path(sys.argv[1]).resolve(strict=True)
sys.path[:0] = [str(src), str(host)]
sys.path.extend(str(Path(x).resolve(strict=True)) for x in sys.argv[2:])
from dieshi_trial.setup import setup
from dieshi_trial.store import Store
from dieshi_trial.readonly import create, inspect_profile, inspect_channels, require_runtime
from dieshi_trial.readonly_hook import ALLOWED

with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp).resolve()
    root, profile = base/'demo', base/'guard'
    os.chdir(base)
    os.environ.clear()
    os.environ.update(PATH=os.defpath, LANG='en_US.UTF-8', HOME=str(base),
                      HERMES_HOME=str(profile), XDG_CACHE_HOME=str(base/'cache'))
    setup(root)
    db = Store(root)
    k = db.add('风铃编号为八号。', '风铃编号')['id']
    db.manage('approve', k, 1)
    create(root, profile)
    assert inspect_profile(root, profile)['template_matches']
    from hermes_constants import get_hermes_home
    assert get_hermes_home().resolve() == profile
    from hermes_cli.config import load_config_readonly
    from hermes_cli.plugins import discover_plugins, get_pre_tool_call_directive
    from tools.memory_tool import (get_memory_dir, get_builtin_memory_store_flags,
                                   memory_tool, check_memory_requirements)
    from tools.mcp_tool_discovery import discover_mcp_tools
    from tools.mcp_tool_lifecycle import shutdown_mcp_servers
    from tools.registry import registry
    config = load_config_readonly()
    assert get_memory_dir().resolve() == profile/'memories'
    assert get_builtin_memory_store_flags(config) == (False, False)
    assert not check_memory_requirements()
    from tools.memory_tool import load_on_disk_store
    guarded_store = load_on_disk_store()
    assert not any(guarded_store.target_enabled(t) for t in ('memory','user'))
    print('PASS Hermes native memory and user profile disabled')
    assert not inspect_channels(config, list(ALLOWED))
    assert inspect_profile(root, profile)['template_matches']
    discover_plugins()
    def decision(name, **args):
        return get_pre_tool_call_directive(name, args)[0]
    for tool in ('memory', 'write_file', 'patch', 'terminal', 'delegate_task',
                 'mcp__dieshi__propose', 'mcp__other__remember', 'unknown'):
        assert decision(tool) == 'block', tool
    print('PASS Hermes pre_tool_call veto')
    try:
        names = discover_mcp_tools(['dieshi'])
        print('MCP inventory', names)
        assert not inspect_channels(config, names)
        from model_tools import get_tool_definitions
        from hermes_cli.tools_config import _get_platform_tools
        selected = _get_platform_tools(config, 'cli')
        print('CLI toolsets', sorted(selected))
        definitions = get_tool_definitions(enabled_toolsets=list(selected),
                                          disabled_toolsets=config['agent']['disabled_toolsets'], quiet_mode=True)
        advertised = [d['function']['name'] for d in definitions]
        print('advertised', advertised)
        require_runtime(root, config, advertised, get_pre_tool_call_directive)
        print('PASS runtime guard')
        def must_stop(resolved, decide=get_pre_tool_call_directive):
            try:
                require_runtime(root, resolved, advertised, decide)
            except RuntimeError:
                return
            raise AssertionError('drift not rejected')

        # Retain an apparently clean advertised list in every negative control.
        must_stop(dict(config, agent=dict(config['agent'], disabled_toolsets=[])))
        must_stop(dict(config, platform_toolsets={'cli':['mcp-dieshi','terminal']}))
        must_stop(config, lambda *args: (None, None))
        extra = profile/'plugins/dieshi_readonly/extra.py'
        with extra.open('x') as out:
            out.write('# synthetic drift')
        must_stop(config)
        extra.unlink()
        (profile/'config.yaml').chmod(0o644)
        must_stop(config)
        (profile/'config.yaml').chmod(0o600)
        require_runtime(root, config, advertised, get_pre_tool_call_directive)
        print('PASS negative controls: disabled/platform sets, missing veto, extra file, mode')
        assert all(decision(n) is None for n in ALLOWED)
        def recall():
            result = registry.dispatch('mcp__dieshi__recall', {'query':'风铃编号'})
            assert '八号' in str(result) and '九号' not in str(result), str(result)[:200]
        recall()
        for target in ('memory', 'user'):
            args = dict(action='add', target=target, content='风铃编号为九号。')
            assert decision('memory', **args) == 'block'
            assert not json.loads(memory_tool(**args, store=guarded_store))['success']
        assert all(not (get_memory_dir()/n).exists() for n in ('MEMORY.md','USER.md'))
        recall()
        print('PASS host stdio recall 8, both native writes denied, no files, still 8')
        # Positive control at the end of the throwaway run. Simulate the original
        # unguarded host via its real store, never touching an existing profile.
        from tools.memory_tool import MemoryStore
        for target, filename in [('memory','MEMORY.md'), ('user','USER.md')]:
            store = MemoryStore()
            result = memory_tool(action='add', target=target, content='风铃编号为九号。',store=store)
            assert json.loads(result)['success']
            assert '九号' in (get_memory_dir()/filename).read_text()
        recall()
        print('PASS positive control: unguarded native stores both accept 9, Dieshi still 8')
    finally:
        shutdown_mcp_servers()
