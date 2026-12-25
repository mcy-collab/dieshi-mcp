"""Operator transport for a single authorized interaction, never a global hook.

The host owns MCP access. This command has no tokens or endpoint arguments.
Only a host-approved event kind and opaque event id cross the queue boundary.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dieshi_plugins.heartwave import Outbox, KINDS, event_key


def channel(name, arguments):
    print(json.dumps({"tool": name, "arguments": arguments}, ensure_ascii=False), flush=True)
    data = sys.stdin.buffer.readline(32769)
    if not data or len(data) > 32768:
        raise OSError()
    return json.loads(data)


def main():
    os.umask(0o077)
    if sys.stdin.isatty():
        import termios
        attr = termios.tcgetattr(sys.stdin)
        attr[3] &= ~termios.ECHO
        termios.tcsetattr(sys.stdin, termios.TCSANOW, attr)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--queue", type=Path, required=True)
    p.add_argument("--instance", required=True)
    p.add_argument("--owner", required=True)
    p.add_argument("--kind", choices=list(KINDS), required=True)
    p.add_argument("--thread", required=True)
    p.add_argument("--turn", required=True)
    p.add_argument("--at", type=float, required=True)
    args = p.parse_args()
    queue = Outbox(args.queue, owner=args.owner, instance=args.instance)
    key = event_key(args.thread, args.turn)
    queue.enqueue(key, args.kind, args.at)
    result = queue.deliver(key, channel, lambda: True)
    print(json.dumps({"result": result}, ensure_ascii=False), flush=True)
    return 0 if result["phase"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())
