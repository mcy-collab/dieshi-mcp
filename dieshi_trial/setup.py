"""Install one isolated data directory. Never modify a host's configuration."""
import argparse
import json
import os
from pathlib import Path
import sys

from dieshi_trial import changes
from dieshi_trial.store import initialize, Store

SOURCE = Path(__file__).resolve().parent.parent


def setup(path, *, existing=False, candidates=False):
    path = Path(path).expanduser()
    if not path.is_absolute() or path.is_symlink() or '..' in path.parts:
        raise ValueError('请指定绝对路径，不使用软链接或 ..')
    root = path.resolve()
    if SOURCE == root or SOURCE in root.parents:
        raise ValueError('请把数据目录放在源码目录外')
    if existing:
        db = Store(root)
        if db.owner != 'offline-pilot' or db.scope != 'private':
            raise ValueError('仅接受兼容的独立私人试用库')
        with db.tx() as c:
            c.execute('SELECT ticket FROM requests LIMIT 0')
    else:
        db = initialize(root, owner='offline-pilot')
        changes.enable(db)
    args = ['-I', '-S', '-B', str(SOURCE), '--root', str(root), 'mcp']
    if candidates:
        args.append('--candidates')
    return {'mcpServers': {'dieshi': {'command': sys.executable, 'args': args}}}


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--existing', action='store_true', help='只为已有试用库输出配置')
    parser.add_argument('--candidates', action='store_true', help='允许提交候选，无批准权')
    args = parser.parse_args()
    try:
        config = setup(args.root, existing=args.existing, candidates=args.candidates)
    except FileExistsError:
        parser.error('目录已存在，未覆盖。选新目录或核实后使用 --existing')
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(config, ensure_ascii=False, indent=2))
