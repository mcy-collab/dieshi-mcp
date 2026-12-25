"""Generate and inspect an isolated Hermes CLI profile. Never edit a live profile."""
import argparse
import json
import os
import stat
from pathlib import Path

from .readonly_hook import ALLOWED
from .setup import SOURCE, setup

NAME = 'dieshi_readonly'
PLUGIN = Path('plugins') / NAME
MANIFEST = 'name: dieshi_readonly\nversion: 1.0.0\ndescription: Read-only Dieshi CLI\nhooks:\n  - pre_tool_call\n'


class GuardError(RuntimeError):
    """Only fixed, non-sensitive diagnostics may be shown by the dedicated CLI."""


def config_for(root):
    server = setup(root, existing=True)['mcpServers']['dieshi']
    server['tools'] = {'include': ['status', 'recall']}
    return dict(memory=dict(memory_enabled=False, user_profile_enabled=False, provider=''),
                agent=dict(disabled_toolsets=['memory']),
                tools=dict(tool_search=dict(enabled='off')),
                platform_toolsets=dict(cli=['mcp-dieshi']),
                plugins=dict(enabled=[NAME]), mcp_servers=dict(dieshi=server))


def _config_issues(config):
    """Check a resolved host inventory. Do not retain or print paths, names or values."""
    issues = []
    if type(config) is not dict:
        return ['host_unknown']
    memory = config.get('memory')
    if type(memory) is not dict:
        memory = {}
    for key in ('memory_enabled', 'user_profile_enabled'):
        if memory.get(key) is not False:
            issues.append(key)
    if 'provider' not in memory or memory['provider'] not in ('', None):
        issues.append('external_provider')
    agent = config.get('agent')
    if type(agent) is not dict or agent.get('disabled_toolsets') != ['memory']:
        issues.append('disabled_toolsets')
    if config.get('platform_toolsets') != {'cli': ['mcp-dieshi']}:
        issues.append('platform_toolsets')
    servers = config.get('mcp_servers')
    if type(servers) is not dict or set(servers) != {'dieshi'}:
        issues.append('mcp_inventory')
    return issues


def _tool_issues(tools):
    issues = []
    if type(tools) not in (list, tuple) or not all(type(n) is str for n in tools):
        issues.append('tools_unverified')
    elif len(tools) != len(ALLOWED) or set(tools) != ALLOWED:
        issues.append('unexpected_or_missing_tools')
    return issues


def inspect_channels(config, tools=None):
    return _config_issues(config) + _tool_issues(tools)


def require_config(root, profile, config):
    if not profile or os.environ.get('HERMES_HOME') != profile:
        raise GuardError('未绑定专用宿主目录或目录已切换')
    try:
        inspect_profile(root, profile)
    except (OSError, ValueError, RuntimeError) as exc:
        raise GuardError('专用配置或插件不符合模板，停止调用') from exc
    if _config_issues(config):
        raise GuardError('宿主记忆或工具清单不符合只读条件')
    server = config['mcp_servers']['dieshi']
    expected = config_for(root)['mcp_servers']['dieshi']
    plugins, tools = config.get('plugins'), config.get('tools')
    if (server != expected or type(plugins) is not dict or plugins.get('enabled') != [NAME]
            or type(tools) is not dict or type(tools.get('tool_search')) is not dict
            or tools['tool_search'].get('enabled') != 'off'):
        raise GuardError('接入配置不匹配')


def _check_binding(root, profile, config, advertised):
    require_config(root, profile, config)
    if _tool_issues(advertised):
        raise GuardError('宿主记忆或工具清单不符合只读条件')


def require_runtime(root, config, advertised, directive):
    """Trusted, isolated Hermes process only. No fallback to a default home."""
    profile = os.environ.get('HERMES_HOME')
    _check_binding(root, profile, config, advertised)
    for name in ('memory','write_file','patch','terminal','execute_code','delegate_task',
                 'tool_call','mcp__other__remember','mcp__dieshi__propose','unknown'):
        action, reason = directive(name, {})
        if action != 'block' or not reason:
            raise GuardError('宿主未拦截非只读工具')
    for name in ALLOWED:
        if directive(name, {})[0] is not None:
            raise GuardError('只读工具不可用')
    # A host callback may mutate either the loaded inventory or the files.
    _check_binding(root, profile, config, advertised)


def files(root):
    config = json.dumps(config_for(root), ensure_ascii=False, indent=2) + '\n'
    return {Path('config.yaml'): config.encode(),
            PLUGIN/'__init__.py': Path(__file__).with_name('readonly_hook.py').read_bytes(),
            PLUGIN/'plugin.yaml': MANIFEST.encode()}


def profile_path(root, profile):
    p = Path(profile)
    if not p.is_absolute() or p.resolve() != p or p.name in ('default', '.hermes'):
        raise ValueError
    for other in (SOURCE, Path(root).resolve()):
        if p == other or p in other.parents or other in p.parents:
            raise ValueError
    return p


def create(root, profile):
    p = profile_path(root, profile)
    expected = files(root)
    p.mkdir(mode=0o700, exist_ok=False)
    (p/'plugins').mkdir(mode=0o700)
    (p/PLUGIN).mkdir(mode=0o700)
    # Write the config last. Never replace or merge an existing file.
    for rel, content in reversed(list(expected.items())):
        with (p/rel).open('xb') as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(content)


def _metadata(info, directory):
    kind, mode = (stat.S_ISDIR, 0o700) if directory else (stat.S_ISREG, 0o600)
    if (not kind(info.st_mode) or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != mode or (not directory and info.st_nlink != 1)):
        raise ValueError('目录或文件类型、归属、权限或链接不符合专用配置')


def _inspect_node(parent, name, tree):
    """Open relative to pinned directories. Never follow links or read special files."""
    directory = isinstance(tree, dict)
    before = os.stat(name, dir_fd=parent, follow_symlinks=False)
    _metadata(before, directory)
    flags = os.O_RDONLY | os.O_NOFOLLOW | (os.O_DIRECTORY if directory else os.O_NONBLOCK)
    fd = os.open(name, flags, dir_fd=parent)
    try:
        opened = os.fstat(fd)
        _metadata(opened, directory)
        if not os.path.samestat(before, opened):
            raise ValueError
        if directory:
            # Hermes creates its own state directories. Only the plugin tree is closed.
            if parent is None:
                if any(name.casefold() == '.env' for name in os.listdir(fd)):
                    raise ValueError
            elif set(os.listdir(fd)) != set(tree):
                raise ValueError
            for child, content in tree.items():
                _inspect_node(fd, child, content)
        elif opened.st_size != len(tree) or os.read(fd, len(tree) + 1) != tree:
            raise ValueError
        after = os.stat(name, dir_fd=parent, follow_symlinks=False)
        _metadata(after, directory)
        if not os.path.samestat(opened, after) or opened.st_ctime_ns != after.st_ctime_ns:
            raise ValueError
    finally:
        os.close(fd)


def inspect_profile(root, profile):
    p = profile_path(root, profile)
    tree = {}
    for rel, content in files(root).items():
        node = tree
        for part in rel.parts[:-1]:
            node = node.setdefault(part, {})
        node[rel.name] = content
    try:
        _inspect_node(None, p, tree)
    except OSError as exc:
        raise ValueError('专用配置不可核验') from exc
    return dict(template_matches=True, runtime_verified=False, global_readonly=False,
                next='仅模板一致。启动前还需核验宿主实际工具、插件与隔离目录。')


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['create', 'check'])
    parser.add_argument('--root', required=True)
    parser.add_argument('--profile', required=True)
    args = parser.parse_args()
    try:
        if args.action == 'create':
            create(args.root, args.profile)
        result = inspect_profile(args.root, args.profile)
    except Exception:
        parser.error('专用配置创建或核验失败。请勿启动，检查试用库、全新目录、归属、模板和权限。')
    print(json.dumps(result, ensure_ascii=False))
