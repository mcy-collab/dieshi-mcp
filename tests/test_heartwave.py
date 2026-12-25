"""All MCP results here are simulated. No live tools or credentials."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault, Invalid as LedgerError
from dieshi_host.official import Official
from dieshi_plugins.official import HEARTWAVE
from dieshi_plugins.heartwave import (
    READ, WRITE, TARGET, KINDS, Invalid, Outbox, event_key, unwrap,
)

BEGAN, ENDED, CANCEL = "UserPromptSubmit", "Stop", "Interrupt"
WHO = "offline-pilot"
SID = "session-simulation"
KIND = "official.exchange"
EV = event_key(SID, "t1")
HOST = dict(owner=WHO, live=True, human=True)


class Peer:
    def __init__(self):
        self.now = 1900000000
        self.conversation = self.now - 200
        self.rev = 20
        self.seen = set()
        self.io = []
        self.after = lambda name, out: out
        self.no_advance = False

    def snapshot(self):
        return dict(agent=TARGET, revision=self.rev, consciousness="awake" if self.seen else "sleeping",
                    lastConversationAt=datetime.fromtimestamp(self.conversation,timezone.utc).isoformat())

    def __call__(self, tool, args):
        self.io.append((tool, args))
        if tool == READ and args == {}:
            result = self.snapshot()
        elif tool == WRITE and set(args) == {"event_id","text"} and args["text"] in KINDS.values():
            key, before = args["event_id"], self.rev
            fresh = key not in self.seen
            if fresh:
                self.seen.add(key)
                self.rev += 2
                if not self.no_advance:
                    self.conversation = self.now
            result = dict(ok=True,event_id=key, written=fresh, duplicate=not fresh,
                          revision=dict(before=before,after=self.rev), interaction=dict(applied=fresh))
        else:
            raise ValueError("unexpected tool or argument")
        return self.after(tool, result)

    @property
    def names(self):
        return [t for t, _ in self.io]


def envelope(kind, turn="t1", session=SID, **extras):
    return dict(hook_event_name=kind,session_id=session,turn_id=turn,
                stop_hook_active=False,prompt="never-copy-my-prompt",
                last_assistant_message="never-copy-answer",
                transcript_path="/never/read/a/transcript") | extras


class Fixture(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root/"interaction.db"
        self.peer = Peer()
        self.clock = lambda: self.peer.now
        self.allowed = True
        self.v = Vault.create(self.root/"demo",owner=WHO,scope="private")
        self.engine = self.build()

    def build(self):
        return Engine(self.v,approved=(HEARTWAVE,))

    def make(self, **kw):
        engine = kw.pop("engine",self.engine)
        return Official(engine, **(dict(owner=WHO, session=SID, installation="test",
            queue=self.path, granted=lambda:self.allowed, call_tool=self.peer, clock=self.clock) | kw))

    def send(self, service, kind, turn="t1", session=SID, **kw):
        return service.event(envelope(kind,turn,session,**kw),**HOST)["status"]

    def full(self, service):
        self.assertEqual(self.send(service,BEGAN),"ready")
        return self.send(service,ENDED)

    def start(self):
        x=self.make()
        x.enable()
        return x

    def queue(self):
        return Outbox(self.path,owner=WHO,instance="test",clock=self.clock)


class SessionTest(Fixture):
    def test_end_to_end_and_minimum_payload(self):
        x = self.start()
        self.assertEqual(self.full(x),"verified")
        self.assertEqual(self.peer.io,[(READ,{}),(WRITE,dict(event_id=EV,text=KINDS[KIND])),(READ,{})])
        self.assertEqual(self.v.history(),[])
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertEqual(self.send(x,BEGAN),"duplicate")
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertFalse(x.recover())
        self.assertEqual(self.peer.names,[READ,WRITE,READ])
        data = self.path.read_bytes()
        for word in ("never-copy",SID,WHO,"/never/read",KINDS[KIND]):
            self.assertNotIn(word.encode(),data)
        self.assertEqual(x._queue.get(EV)["observed"],22)

    def test_disabled_no_file_or_tool(self):
        x=self.make()
        self.assertEqual(self.send(x,BEGAN),"disabled")
        self.allowed=False
        with self.assertRaises(LedgerError):
            x.enable()
        self.assertFalse(self.path.exists())
        self.assertFalse(self.peer.io)

    def test_consent_not_transferable(self):
        with self.assertRaises(LedgerError):
            self.make(owner="other")
        x=self.start()
        self.assertEqual(self.send(x,BEGAN),"ready")
        self.allowed=False
        self.assertEqual(self.send(x,ENDED),"denied")
        self.allowed=True
        x.enable()
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertFalse(self.peer.io)

    def test_only_live_main_bound_human_turn(self):
        x=self.start()
        for options in (dict(owner="someone"),dict(live=False),dict(human=False),dict(live=1)):
            self.assertEqual(x.event(envelope(BEGAN),**(HOST|options))["status"],"ignored")
        for overrides in (dict(agent_id="a"),dict(agent_type="worker"),dict(subagent_id="a"),
                          dict(is_replay=True),dict(hook_event_name="SubagentStop"),
                          dict(session_id="other"),dict(turn_id=""),dict(turn_id="../test"),
                          dict(hook_event_name=[]),dict(turn_id=None)):
            self.assertEqual(x.event(envelope(BEGAN)|overrides,**HOST)["status"],"ignored")
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertEqual(self.send(x,BEGAN),"ready")
        self.assertEqual(self.send(x,ENDED,"t2"),"ignored")
        self.assertEqual(self.send(x,ENDED,stop_hook_active=True),"ignored")
        self.assertEqual(self.send(x,ENDED,stop_hook_active=None),"ignored")
        self.assertEqual(self.send(x,CANCEL),"cancelled")
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertFalse(self.peer.io)

    def test_interrupted_open_pair_not_replayed(self):
        x=self.start()
        self.send(x,BEGAN)
        x.disable()
        x.enable()
        self.assertEqual(self.send(x,ENDED),"ignored")
        self.assertFalse(self.peer.io)

    def test_two_sessions_one_engine(self):
        x=self.start()
        second=Peer()
        y=self.make(session="other",queue=self.root/"second.db",call_tool=second)
        y.enable()
        self.assertEqual(self.send(x,BEGAN),"ready")
        self.assertEqual(self.send(y,BEGAN,session="other"),"ready")
        self.assertEqual(self.send(y,ENDED),"ignored")
        self.assertEqual(self.peer.names,[])
        x.disable()
        self.assertEqual(self.send(y,ENDED,session="other"),"verified")
        self.assertEqual(second.seen,{event_key("other","t1")})
        self.assertFalse(self.peer.io)

    def test_conflicting_session_ignored(self):
        x=self.start()
        with self.assertRaises(LedgerError):
            self.make().enable()
        with self.assertRaises(Invalid):
            self.make(session="other").enable()
        self.assertEqual(self.full(x),"verified")

    def test_time_and_replay(self):
        x=self.start()
        self.assertEqual(x.event(envelope(BEGAN),**HOST,received_at=self.clock()-901)["status"],"unavailable")
        self.assertEqual(self.send(x,BEGAN),"ready")
        self.peer.now+=901
        self.assertEqual(self.send(x,ENDED),"expired")
        self.assertFalse(self.peer.io)

    def test_once_under_concurrency(self):
        x=self.start()
        self.send(x,BEGAN)
        with ThreadPoolExecutor(max_workers=8) as p:
            responses=list(p.map(lambda _:self.send(x,ENDED),range(16)))
        self.assertEqual(responses.count("verified"),1)
        self.assertEqual(responses.count("ignored"),15)
        self.assertEqual(self.peer.names,[READ,WRITE,READ])

    def test_disconnect_only_read_after_ack_on_reopen(self):
        x=self.start()
        def outage(t,r):
            if t==READ and self.peer.seen:
                raise TimeoutError("do not log")
            return r
        self.peer.after=outage
        self.assertEqual(self.full(x),"verify")
        self.assertEqual(x.recover(),[])
        y=self.make(engine=self.build())
        y.enable()
        self.peer.after=lambda t,r:r
        self.peer.now+=3
        self.assertEqual(y.recover()[0]["status"],"verified")
        self.assertEqual(self.peer.names,[READ,WRITE,READ,READ])
        self.assertNotIn(b"do not log",self.path.read_bytes())

    def test_lost_ack_retries_only_original_id(self):
        x=self.start()
        def lost(t,r):
            if t==WRITE:
                raise TimeoutError()
            return r
        self.peer.after=lost
        self.assertEqual(self.full(x),"pending")
        self.peer.after=lambda t,r:r
        self.peer.now+=3
        self.assertEqual(x.recover()[0]["status"],"verified")
        self.assertEqual(self.peer.names,[READ,WRITE,READ,WRITE,READ])
        self.assertEqual(self.peer.io[1],self.peer.io[3])
        self.assertEqual(self.peer.rev,22)
        self.assertEqual(x._queue.get(EV)["outcome"],"duplicate")

    def test_delayed_snapshot(self):
        x=self.start()
        self.peer.after=lambda t,r: (r|dict(revision=20)) if t==READ else r
        self.assertEqual(self.full(x),"verify")
        self.peer.after=lambda t,r:r
        self.peer.now+=3
        self.assertEqual(x.recover()[0]["status"],"verified")
        self.assertEqual(self.peer.names,[READ,WRITE,READ,READ])

    def test_read_only_never_mistaken_for_update(self):
        x=self.start()
        self.peer.no_advance=True
        self.assertEqual(self.full(x),"recorded")
        self.assertEqual(x._queue.get(EV)["present"],0)
        self.assertFalse(x.recover())

    def test_receipt_not_applied_is_not_success(self):
        x=self.start()
        self.peer.after=lambda t,r:(r|dict(interaction=dict(applied=False))) if t==WRITE else r
        self.assertEqual(self.full(x),"recorded")
        self.assertEqual(x._queue.get(EV)["outcome"],"not_applied")

    def test_revoke_after_read(self):
        x=self.start()
        def drop(t,r):
            self.allowed=False
            return r
        self.peer.after=drop
        self.assertEqual(self.full(x),"revoked")
        self.assertEqual(self.peer.names,[READ])

    def test_disable_during_write(self):
        x=self.start()
        def close(t,r):
            if t==WRITE:
                x.disable()
            return r
        self.peer.after=close
        self.assertEqual(self.full(x),"revoked")
        x.enable()
        self.assertFalse(x.recover())
        self.assertEqual(self.peer.names,[READ,WRITE])

    def test_removal_revokes_pending(self):
        x=self.start()
        def offline(t,r):
            raise OSError()
        self.peer.after=offline
        self.assertEqual(self.full(x),"pending")
        self.engine.plugins.remove(HEARTWAVE.id)
        self.peer.now+=5
        x.enable()
        self.assertFalse(x.recover())
        self.assertEqual(x._queue.get(EV)["phase"],"revoked")
        self.assertEqual(self.peer.names,[READ])

    def test_partial_pair_can_resume_after_host_restart(self):
        self.send(self.start(),BEGAN)
        y=self.make(engine=self.build())
        y.enable()
        self.assertEqual(self.send(y,ENDED),"verified")
        self.assertEqual(self.peer.names,[READ,WRITE,READ])


class QueueTest(Fixture):
    def test_owner_binding_file_private(self):
        q=self.queue()
        with self.assertRaises(Invalid):
            Outbox(self.path,owner="someone",instance="test")
        with self.assertRaises(Invalid):
            Outbox(self.path,owner=WHO,instance="new")
        with self.assertRaises(Invalid):
            Outbox("relative",owner=WHO,instance="test")
        if sys.platform=="win32":
            return
        self.path.chmod(0o644)
        with self.assertRaises(Invalid):
            q.get(EV)

    def test_id_and_kind(self):
        q=self.queue()
        self.assertRegex(EV,r"^hw_[0-9a-f]{60}$")
        self.assertNotEqual(EV,event_key(SID,"t2"))
        self.assertNotEqual(EV,event_key("t1",SID))
        with self.assertRaises(Invalid):
            event_key(SID,"hello world")
        for key,kind,now in [(EV,"not-on-list",self.clock()),(EV,KIND,self.clock()-901),
                             (EV,KIND,self.clock()+8),("missing",KIND,self.clock())]:
            with self.assertRaises(Invalid):
                q.enqueue(key,kind,now)
        self.assertEqual(q.enqueue(EV,KIND,self.clock()),"queued")
        with self.assertRaises(Invalid):
            q.enqueue(EV,"codex.stop",self.clock())
        self.assertEqual(q.enqueue(EV,KIND,self.clock()),"duplicate")
        self.assertEqual(q.ready(),[EV])

    def test_phase_persisted_after_process_crash(self):
        q=self.queue()
        q.enqueue(EV,KIND,self.clock())
        def crash(t,r):
            if t==READ and self.peer.seen:
                raise SystemExit(4)
            return r
        self.peer.after=crash
        with self.assertRaises(SystemExit):
            q.deliver(EV,self.peer,lambda:True)
        self.assertFalse(q.ready())
        self.peer.now+=61
        self.peer.after=lambda t,r:r
        self.assertEqual(self.queue().deliver(EV,self.peer,lambda:True)["phase"],"verified")
        self.assertEqual(self.peer.names,[READ,WRITE,READ,READ])

    def test_expires_does_not_send(self):
        q=self.queue()
        q.enqueue(EV,KIND,self.clock())
        self.peer.now+=1000
        self.assertEqual(q.deliver(EV,self.peer,lambda:True)["phase"],"review")
        self.assertFalse(self.peer.io)

    def test_leases_rechecked(self):
        q=self.queue()
        q.enqueue(EV,KIND,self.clock())
        def slow(t,r):
            self.peer.now+=65
            return r
        self.peer.after=slow
        self.assertEqual(q.deliver(EV,self.peer,lambda:True)["phase"],"pending")
        self.assertEqual(self.peer.names,[READ])
        self.assertEqual(q.ready(),[EV])

    def test_malformed_snapshot_or_wrong_target(self):
        for i,changes in enumerate([{"agent":"wrong"},{"revision":True},{"revision":-1},
                          {"error":True},{"consciousness":""},{"lastConversationAt":"missing"}]):
            with self.subTest(i=i):
                key=event_key(SID,str(i))
                q=self.queue()
                q.enqueue(key,KIND,self.clock())
                self.peer.after=lambda t,r:r|changes
                self.assertEqual(q.deliver(key,self.peer,lambda:True)["phase"],"review")
        self.assertEqual(set(self.peer.names),{READ})

    def test_write_receipt_must_be_this_event(self):
        for i,changes in enumerate([{"event_id":"wrong"},{"written":1},{"ok":False},
                        {"revision":{"before":20,"after":19}},{"written":True,"duplicate":True},
                        {"interaction":{}},{"interaction":{"applied":1}}]):
            with self.subTest(i=i):
                key=event_key(SID,str(i))
                q=self.queue()
                q.enqueue(key,KIND,self.clock())
                self.peer.after=lambda t,r:r|changes if t==WRITE else r
                self.assertEqual(q.deliver(key,self.peer,lambda:True)["phase"],"review")
                self.assertFalse(q.ready())

    def test_mcp_sdk_envelope(self):
        data={"a":12}
        reply=dict(content=[dict(type="text",text=json.dumps(data))],isError=False)
        self.assertEqual(unwrap(reply),data)
        for obj in [reply | {"isError":True},dict(content=[]),dict(content=[1]),dict(content=[{}]),
                    "[]","["*100,"x"*32769,dict(isError=True)]:
            with self.assertRaises((ValueError,KeyError)):
                unwrap(obj)

    def test_exhausted(self):
        q=self.queue()
        q.enqueue(EV,KIND,self.clock())
        def outage(t,r):
            raise OSError()
        self.peer.after=outage
        for _ in range(7):
            item=q.deliver(EV,self.peer,lambda:True)
            self.peer.now+=100
        self.assertEqual(item["phase"],"review")
        self.assertEqual(item["attempts"],6)
        self.assertFalse(q.ready())

    def test_transport_over_stdio(self):
        self.peer.now=time.time()
        self.peer.conversation=self.peer.now-200
        args=[sys.executable,"-ISB",str(Path(__file__).resolve().parents[1]/"dieshi_host/channel.py"),
              "--owner",WHO,"--instance","test","--thread",SID,"--turn","t1",
              "--kind",KIND,"--at",str(self.peer.now),"--queue",str(self.path)]
        with subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,
                              encoding="utf-8",cwd=self.root) as p:
            for i in range(3):
                req=json.loads(p.stdout.readline())
                resp=self.peer(req["tool"],req["arguments"])
                reply=dict(content=[dict(type="text",text=json.dumps(resp))],isError=False)
                p.stdin.write(json.dumps(reply)+"\n")
                p.stdin.flush()
            self.assertEqual(json.loads(p.stdout.readline())["result"]["phase"],"verified")
            self.assertEqual(p.wait(timeout=5),0)
        dup=subprocess.run(args,input="",capture_output=True,encoding="utf-8",cwd=self.root,
                           timeout=5,check=True)
        self.assertEqual(json.loads(dup.stdout)["result"]["attempts"],1)
        self.assertEqual(self.peer.names,[READ,WRITE,READ])
