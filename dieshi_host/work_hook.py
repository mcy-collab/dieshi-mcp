"""Mac/Linux command hook input filter. Never starts or installs a service.

A previously authenticated host supplies an ephemeral, private link at launch.
Drop every field except the validated event identifiers. Never send stdout,
transcript contents, diagnostics or developer instructions into the chat.
"""
import json
import os
from pathlib import Path
import socket
import stat
import sys
import time

if __name__=="__main__" and not __package__:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from dieshi_host.official import identifiers


def private(path,kind):
    if not path.is_absolute() or path!=path.resolve():
        return False
    s=path.lstat()
    return (kind(s.st_mode) and s.st_uid==os.getuid() and s.st_mode & 0o077==0
            and (kind==stat.S_ISDIR or s.st_nlink==1))


def handle(link, raw):
    at=time.time()
    if not raw or len(raw)>1024*1024 or os.name!="posix":
        return False
    entry=identifiers(json.loads(raw))
    if not entry:
        return True
    if not private(link.parent,stat.S_ISDIR) or not private(link,stat.S_ISREG) or link.stat().st_size>1024:
        return False
    data=json.loads(link.read_bytes())
    if entry["session_id"]!=data["session"]:
        return True
    target=link.with_suffix(".sock")
    if not private(target,stat.S_ISSOCK):
        return False
    payload=json.dumps(dict(ticket=data["ticket"],event=entry,at=at),separators=(",",":")).encode()
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(.55 if entry["hook_event_name"]=="Interrupt" else 4)
        conn.connect(os.fspath(target))
        conn.sendall(payload+b"\n")
        return conn.recv(10)==b"ok\n"


def main(args):
    try:
        # Fail softly for chat. No fallback tools, retries or alternate stores.
        if len(args)!=2 or args[0]!="--link":
            return 0
        ok=handle(Path(args[1]),sys.stdin.buffer.read(1024*1024+1))
        if not ok:
            print("本次心潮更新未确认，请在本机宿主查看连接状态。",file=sys.stderr)
    except Exception:
        print("心潮接收端不可用，本轮聊天继续。",file=sys.stderr)
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:]))
