"""Exercise the actual command, local receiver and fake house. No live MCP."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from .test_heartwave import Fixture, envelope, HOST, SID, BEGAN, ENDED, CANCEL, READ, WRITE
from dieshi_host.official import identifiers
if os.name=="posix":
    from dieshi_host.relay import local_receiver


class GateTest(Fixture):
    def test_explicit_opt_out_stays_local(self):
        def event(**kw):
            return identifiers(envelope(BEGAN,**kw))
        for prompt in ("不要写心潮","今天这次不要记录","这段别写","不更新心潮",
                       "关闭这一轮的记忆","不许同步这一件事","Do not log this",""):
            self.assertIsNone(event(prompt=prompt),prompt)
        for k in ("is_automation","temporary","incognito","archived","background"):
            self.assertIsNone(event(**{k:True}))
        self.assertEqual(set(event()),{"turn_id","session_id","hook_event_name"})

    def test_simulation_no_credentials(self):
        service=self.make()
        service.enable()
        self.assertEqual(service.event(envelope(BEGAN,prompt="不要写心潮"),**HOST)["status"],"ignored")
        self.assertEqual(service.event(envelope(ENDED),**HOST)["status"],"ignored")
        self.assertFalse(self.peer.io)


@unittest.skipUnless(os.name=="posix","Unix socket integration")
class HookProcessTest(Fixture):
    def run_hook(self, link, kind, turn="t1", **fields):
        raw=envelope(kind,turn=turn,**fields)
        cli=Path(__file__).resolve().parents[1]/"dieshi_host/work_hook.py"
        proc=subprocess.run([sys.executable,"-ISB",str(cli),"--link",str(link)],
                input=json.dumps(raw),capture_output=True,encoding="utf-8",timeout=8,cwd=self.root)
        self.assertEqual(proc.returncode,0)
        self.assertEqual(proc.stdout,"")
        self.assertNotIn("never-copy",proc.stderr)
        return proc.stderr

    def begin(self):
        # New hook processes stamp events with the computer's current time.
        self.peer.now=time.time()
        self.peer.conversation=self.peer.now-200
        service=self.make()
        service.enable()
        self.verified=[]
        return service

    def trust(self,s,t,n):
        self.verified.append((s,t,n))
        return s==SID and t!="unknown"

    def folder(self):
        tmp=tempfile.TemporaryDirectory(dir="/tmp",prefix="ds-")
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name).resolve()

    def test_registered_host_signal_pair_and_double_delivery(self):
        service=self.begin()
        with local_receiver(service,self.folder(),verified_human_event=self.trust) as link:
            self.assertFalse(self.run_hook(link,BEGAN))
            self.assertFalse(self.run_hook(link,ENDED))
            self.assertFalse(self.run_hook(link,ENDED))
            self.assertEqual(self.peer.names,[READ,WRITE,READ])
            self.assertTrue(link.exists())
            self.assertNotIn("never-copy",link.read_text()+str(self.verified))
        self.assertFalse(link.exists())
        self.assertFalse(link.with_suffix(".sock").exists())
        self.assertTrue(self.run_hook(link,BEGAN,"t2"))
        self.assertFalse(service.recover())

    def test_no_blind_trust_in_a_valid_link(self):
        service=self.begin()
        with local_receiver(service,self.folder(),verified_human_event=self.trust) as link:
            self.assertTrue(self.run_hook(link,BEGAN,"unknown"))
            self.assertTrue(self.run_hook(link,ENDED,"unknown"))
            self.assertFalse(self.run_hook(link,BEGAN,"t2",session="other"))
            self.assertFalse(self.run_hook(link,BEGAN,"t2",is_automation=True))
            self.assertFalse(self.run_hook(link,BEGAN,"t2",prompt="本次不要记录"))
            self.assertFalse(self.run_hook(link,ENDED,"t2"))
            self.assertEqual(len(self.verified),3)
        self.assertFalse(self.peer.io)

    def test_stop_after_cancel_or_permission_change(self):
        service=self.begin()
        with local_receiver(service,self.folder(),verified_human_event=self.trust) as link:
            for kind in (BEGAN,CANCEL,ENDED):
                self.assertFalse(self.run_hook(link,kind))
            self.run_hook(link,BEGAN,"t2")
            self.allowed=False
            self.assertTrue(self.run_hook(link,ENDED,"t2"))
        self.assertFalse(self.peer.io)

    def test_no_public_or_changed_link(self):
        service=self.begin()
        with local_receiver(service,self.folder(),verified_human_event=self.trust) as link:
            link.chmod(0o644)
            self.assertTrue(self.run_hook(link,BEGAN))
            link.chmod(0o600)
            link.write_text(json.dumps({"session":SID,"ticket":"wrong"}))
            self.assertTrue(self.run_hook(link,BEGAN))
            self.assertFalse(self.verified)
        self.assertFalse(self.peer.io)
