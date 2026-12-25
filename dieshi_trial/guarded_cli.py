"""Dedicated Hermes CLI with a disposable profile. Never bootstrap the daily agent."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def launch(argv):
    from .guarded_turn import endpoint
    parser = argparse.ArgumentParser(prog='hermes-readonly', description=__doc__)
    parser.add_argument('--hermes', required=True, type=Path)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--sdk', action='append', default=[], type=Path)
    parser.add_argument('--model')
    parser.add_argument('--endpoint')
    opts = parser.parse_args(argv)
    if not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode:
        parser.error('请用 python3 -ISB 启动')
    if opts.model is not None or opts.endpoint is not None:
        if not (opts.model and opts.model.strip() and opts.endpoint):
            parser.error('必须同时指定模型和完整 Chat Completions 地址')
        try:
            endpoint(opts.endpoint)
        except ValueError:
            parser.error('模型地址不符合专用入口要求')
        if sys.stdin.isatty():
            parser.error('为防止密钥回显，请通过专用管道输入单行 JSON')
    try:
        host = opts.hermes.resolve(strict=True)
        if not (host/'tools/memory_tool.py').is_file() or opts.root.is_symlink():
            raise ValueError
        cmd = [host/'venv/bin/python', '-IB', Path(__file__).resolve(), host,
               opts.root.resolve(strict=True), opts.model or '', opts.endpoint or '',
               *(p.resolve(strict=True) for p in opts.sdk)]
        with tempfile.TemporaryDirectory(prefix='dieshi-session-') as tmp:
            base = Path(tmp).resolve()
            env = dict(PATH=os.defpath, LANG='en_US.UTF-8', HOME=str(base),
                       HERMES_HOME=str(base/'guard'), XDG_CACHE_HOME=str(base/'cache'),
                       TMPDIR=str(base))
            return subprocess.run(cmd, cwd=base, env=env,
                                  stdin=None if opts.model else subprocess.DEVNULL,
                                  timeout=240).returncode
    except (OSError, ValueError, subprocess.TimeoutExpired):
        parser.error('专用进程未能启动或已超时，停止会话')


def session(host, root, model, url, deps):
    # Virtualenv interpreter and the same executable path are used for setup and MCP.
    from dieshi_trial.guarded_turn import complete, require, turn
    from dieshi_trial.readonly import (ALLOWED, create, inspect_profile, require_config,
                                       require_runtime)
    profile = Path(os.environ['HERMES_HOME'])
    require(profile == Path.cwd()/'guard' and Path.home() == Path.cwd())
    require(not os.path.lexists(host/'.env'))
    create(root, profile)
    inspect_profile(root, profile)
    sys.path.insert(1, str(host))
    sys.path.extend(deps)
    from hermes_constants import get_hermes_home
    from hermes_cli.config import load_config_readonly
    from hermes_cli.plugins import discover_plugins, get_pre_tool_call_directive
    from tools.memory_tool import (get_builtin_memory_store_flags, get_memory_dir,
                                   check_memory_requirements, load_on_disk_store)
    from tools.mcp_tool_discovery import discover_mcp_tools
    from tools.mcp_tool_lifecycle import shutdown_mcp_servers

    def config():
        require(get_hermes_home().resolve() == profile)
        inspect_profile(root, profile)
        cfg = load_config_readonly()
        require_config(root, str(profile), cfg)
        require(get_memory_dir().resolve() == profile/'memories')
        require(get_builtin_memory_store_flags(cfg) == (False, False))
        require(not check_memory_requirements())
        store = load_on_disk_store()
        require(not any(store.target_enabled(t) for t in ('memory', 'user')))
        require(not any(os.path.lexists(get_memory_dir()/f) for f in ('MEMORY.md', 'USER.md')))
        return cfg

    config()
    discover_plugins()
    try:
        config()
        inventory = discover_mcp_tools(['dieshi'])
        require(len(inventory) == 2 and set(inventory) == ALLOWED)
        from hermes_cli.tools_config import _get_platform_tools
        from model_tools import get_tool_definitions
        from tools.registry import registry

        def check():
            cfg = config()
            definitions = get_tool_definitions(
                enabled_toolsets=list(_get_platform_tools(cfg, 'cli')),
                disabled_toolsets=cfg['agent']['disabled_toolsets'], quiet_mode=True)
            require(all(d['type'] == 'function' for d in definitions))
            names = [d['function']['name'] for d in definitions]
            require_runtime(root, cfg, names, get_pre_tool_call_directive)
            return definitions

        def dispatch(name, args):
            require(name in ALLOWED and get_pre_tool_call_directive(name, args)[0] is None)
            result = registry.dispatch(name, args)
            if isinstance(result, str):
                try:
                    result = json.loads(result)
                except json.JSONDecodeError:
                    pass
            require(not isinstance(result, dict) or not ('error' in result or result.get('isError')))
            return json.dumps(result, ensure_ascii=False) if not isinstance(result, str) else result

        tools = check()
        if not model:
            return dict(runtime_verified=True, global_readonly=False, model_called=False,
                        tools=sorted(t['function']['name'] for t in tools))
        raw = sys.stdin.buffer.readline(32769)
        require(len(raw) <= 32768)
        from dieshi_core.ledger import Vault, suppressed
        from dieshi_core.engine import Engine
        vault = Vault(root, owner='offline-pilot', scope='private')
        revision = vault.checkpoint()
        request = json.loads(raw)
        def current():
            require(vault.checkpoint() == revision)
            return check()
        window = Engine(vault).bind(owner=vault.owner, scope=vault.scope, session='guard')
        ticket, slot = window.prepare(request['prompt'])
        result = turn(model, request, current, dispatch,
                      lambda key, body: complete(url, key, body),
                      reference=slot['block'],
                      permit_lookup=not suppressed(request['prompt']) and not slot.get('decision'))
        current()
        if ticket is not None:
            require(window.finish(ticket,request['prompt'],result['answer'])['status']=='ready')
        current()
        result.update(runtime_verified=True, model_called=True, native_files_absent=True)
        return result
    finally:
        shutdown_mcp_servers()


if __name__ == '__main__':
    os.umask(0o077)
    if not sys.flags.isolated or not sys.dont_write_bytecode or not __debug__:
        sys.exit('专用子进程要求 -IB 且不能使用 -O')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from dieshi_trial.readonly import GuardError
    try:
        answer = session(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:5], sys.argv[5:])
    except Exception as exc:
        reason = str(exc) if type(exc) is GuardError else type(exc).__name__
        sys.exit('专用会话中止，未切换其他存储或模型。' + reason)
    print(json.dumps(answer, ensure_ascii=False))
