"""Optional, host-owned IPC. Does not read an account, token or URL from a hook.

The owning application must authenticate the human turn independently, connect
to its own authorized MCP client and manage its own command-hook trust prompt.
The endpoint exists only within an explicitly opened binding. Not a scheduler.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
from socketserver import StreamRequestHandler, ThreadingUnixStreamServer
import stat
import threading
import time
from .official import Official, identifiers
from .work_hook import private
from dieshi_core.ledger import require


class _Request(StreamRequestHandler):
    def handle(self):
        try:
            self.request.settimeout(.75)
            line=self.rfile.readline(2049)
            require(len(line)<=2048 and line.endswith(b"\n"))
            data=json.loads(line)
            server=self.server
            require(type(data) is dict and set(data)=={"ticket","event","at"})
            require(type(data["ticket"]) is str and secrets.compare_digest(
                    data["ticket"].encode(),server.ticket.encode()))
            now=time.time()
            require(type(data["at"]) in (int,float) and -1<=now-data["at"]<=6)
            message=data["event"]
            require(message==identifiers(message) and message is not None)
            require(message["session_id"]==server.binding._session)
            # Never accept a model-supplied claim of identity, grant or actor.
            require(server.trusted(message["session_id"],message["turn_id"],
                                   message["hook_event_name"]) is True)
            result=server.binding.event(message,owner=server.binding._owner,
                                        live=True,human=True,received_at=now)
            if result["status"] in ("ready","verified","cancelled","ignored","duplicate"):
                self.wfile.write(b"ok\n")
        except Exception:
            return


class _Socket(ThreadingUnixStreamServer):
    daemon_threads=True

    def handle_error(self,request,client_address):
        pass


@contextmanager
def local_receiver(binding, folder, *, verified_human_event):
    """Provide the ephemeral path only to an approved host's command handler.

    Caller activates the plugin first. On close the permit is revoked. For a
    dropped MCP connection use binding.recover() while consent is still live.
    """
    folder=Path(folder)
    require(private(folder,stat.S_ISDIR) and isinstance(binding,Official)
            and callable(verified_human_event) and binding._engine.plugins.valid(
                binding._permit,binding._session))
    link=folder/(secrets.token_hex(7)+".json")
    target=link.with_suffix(".sock")
    require(len(os.fsencode(target))<=100,"请使用较短的本机私有目录。")
    server=_Socket(str(target),_Request)
    server.ticket=secrets.token_urlsafe(36)
    server.binding=binding
    server.trusted=verified_human_event
    thread=threading.Thread(target=server.serve_forever,args=(.05,),daemon=True)
    identity=None
    sock_inode=target.lstat().st_ino
    try:
        target.chmod(0o600)
        fd=os.open(link,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        identity=os.fstat(fd).st_ino
        with os.fdopen(fd,"w") as stream:
            json.dump(dict(ticket=server.ticket,session=binding._session),stream)
        thread.start()
        yield link
    finally:
        try:
            if thread.is_alive():
                server.shutdown()
                thread.join(timeout=1)
            binding.disable()
        finally:
            server.server_close()
            for item,ino in ((link,identity),(target,sock_inode)):
                try:
                    if ino and item.lstat().st_ino==ino:
                        item.unlink()
                except FileNotFoundError:
                    pass
