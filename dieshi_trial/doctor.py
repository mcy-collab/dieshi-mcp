"""Local readiness only. Never print values of gateway environment variables."""
import argparse
import json
import os
import sqlite3
import sys
from .readonly import inspect_channels
from .setup import setup

REQUIRED = ('DIESHI_PRIVATE_PILOT','DIESHI_RESOURCE','DIESHI_ISSUER','DIESHI_SUBJECT',
            'DIESHI_INTROSPECTION','DIESHI_INTROSPECTION_BASIC')


def diagnose(remote=False, root=None):
    out = dict(mode='https' if remote else 'stdio',python=sys.version.split()[0],
               sqlite=sqlite3.sqlite_version,network_tested=False,ready=False,
               host_writes='unverified',global_readonly=False)
    if remote:
        missing = [name for name in REQUIRED if not os.environ.get(name,'').strip()]
        if missing:
            return dict(out, missing=missing, next='需配置独立私人库、HTTPS 网关及 OAuth 令牌内省。勿粘贴凭据到对话。')
        from .gateway import create_app
        try:
            create_app()
        except Exception:
            return dict(out,next='本地配置未通过。依次检查库权限、资源 /mcp、签发者和内省同源、凭据及来源格式。')
        return dict(out,ready=True,next='仅本地配置通过。仍须验证网关、授权及手机客户端工具列表。')
    if not root:
        return dict(out,next='未指定库。已有库传 --root 绝对路径；空目录安装见 INSTALL.md。')
    try:
        setup(root,existing=True)
    except Exception:
        return dict(out,next='无法读取兼容试用库。检查路径、属主、权限和版本，不要重建原库。')
    return dict(out,ready=True,next='试用库可读。检查宿主原生记忆、用户画像和其他工具，勿视为全局只读。')


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--remote',action='store_true')
    mode.add_argument('--root')
    parser.add_argument('--inventory-stdin',action='store_true',
                        help='从标准输入检查脱敏后的宿主配置与实际工具名 JSON，不能证明运行时隔离')
    args = parser.parse_args()
    result = diagnose(args.remote,args.root)
    if args.inventory_stdin:
        try:
            from .gateway import unique
            data = sys.stdin.buffer.read(65537)
            if len(data) > 65536:
                raise ValueError
            row = json.loads(data.decode('utf-8'),object_pairs_hook=unique)
            issues = inspect_channels(row['config'],row['tools'])
        except Exception:
            issues = ['inventory_invalid']
        result.update(host_writes='unverified' if issues else 'inventory_only',
                      issues=issues, ready=result['ready'] and not issues)
        if issues:
            result['next']='未通过清单检查。保持停用并核对宿主写入渠道。'
    print(json.dumps(result,ensure_ascii=False,indent=2))
    sys.exit(0 if result['ready'] else 1)
