"""No live service or account required."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest

from dieshi_core.ledger import Invalid
from dieshi_host.house import House, KEYS, PROFILE, NAMES, _minimal
from evaluation.house_smoke import RESOURCE, actor, call, confirm, fixture, ui


@unittest.skipUnless(os.name=="posix","Host file permissions are required")
class HomeReads(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.book,self.bridge=fixture(self.root)
        self.addCleanup(self.book.close)
        self.file=self.book.home/PROFILE
        self.seq=confirm(self.book,"纸船在抽屉。")
        self.tools=[{"name":"old"}]
        self.handlers={"old":lambda x:"preserved"}
        self.query={"query":"纸船"}

    def fetch(self,verify=actor,args=None):
        return self.bridge.call("dieshi_recall",self.query if args is None else args,verify)

    def rejected(self,data):
        self.assertIs(data["isError"],True)
        msg=str(data)
        for word in ("抽屉","纸船","demo-reader","sample-only","NOT-FOR-LOGGING",str(self.root)):
            self.assertNotIn(word,msg)

    def test_explicit_actor_and_domain(self):
        for k in KEYS:
            check=lambda:actor(**{k:"another"})
            self.assertFalse(self.bridge.tools(check))
            self.rejected(self.fetch(check))
        for kw in [dict(scopes=("room.admin","home.read")), dict(scopes=("dieshi.read",)),
                   dict(scopes="home.read dieshi.read"), dict(allowed_actors=("demo-reader","other")),
                   dict(allowed_actors=()),dict(auth_method="cookie")]:
            self.rejected(self.fetch(lambda:actor(**kw)))
        self.assertRaises(Invalid,House,self.book.home,resource="https://another.example/mcp")

    def test_abort_during_grant_rotation_and_error(self):
        for mode in ("revoked","new","version","private"):
            cnt=[]
            def current():
                cnt.append(1)
                if len(cnt)>1:
                    if mode=="revoked":
                        raise RuntimeError("NOT-FOR-LOGGING")
                    if mode=="new":return actor(grant_id="new")
                    if mode=="version":ui(self.book,"pause",confirmed=True,id=self.seq)
                    if mode=="private":self.file.rename(self.root/"unpaired")
                return actor()
            self.rejected(self.fetch(current))
            self.assertEqual(len(cnt),2)

    def test_only_one_current_fact_and_no_identifiers(self):
        before=self.book.v.checkpoint()
        self.assertFalse(self.fetch()["isError"])
        body=json.loads(self.fetch()["content"][0]["text"])
        self.assertEqual(body["action"],"replace")
        self.assertLessEqual(len(body["block"].encode()),1200)
        data=json.loads(body["block"].split("\n",1)[1])
        self.assertEqual(data,{"notes":["纸船在抽屉。"]})
        self.assertEqual(self.book.v.checkpoint(),before)
        confirm(self.book,"纸船在柜子。")
        p=str(self.fetch())
        self.assertIn("柜子",p)
        self.assertNotIn("抽屉",p)
        self.assertFalse(_minimal(dict(action="replace",block='x\n{"route":"daily","state":"hit","facts":[]}'))["block"])

    def test_no_override_or_write(self):
        for item in ({},None,[],False,"x",{"query":7},{"query":" "},{"query":"样"*161}):
            self.rejected(self.bridge.call(NAMES[1],item,actor))
        for k in ("room_id","actor","home","scope","endpoint","other","history","authorization"):
            self.rejected(self.fetch(args=self.query|{k:"substitute"}))
        for name in ("approve","dieshi_save","dieshi_status","memory_search","dieshi_propose"):
            self.rejected(self.bridge.call(name,self.query,actor))
        self.assertEqual(len(self.book.v.history()),1)

    def test_refusal_and_unrelated_questions(self):
        for q in ("别查纸船","写个关于纸船的故事","听说过其他东西吗","如果纸船有眼睛"):
            got=self.fetch(args={"query":q})
            self.assertFalse(got["isError"])
            self.assertEqual(json.loads(got["content"][0]["text"]),{"action":"clear","block":""})

    def test_ephemeral_registry_preserves_old_handlers(self):
        current=[actor()]
        tools,h=self.bridge.registry(self.tools,self.handlers,lambda:current[0])
        self.assertEqual([x["name"] for x in tools],["old",*NAMES])
        self.assertEqual(set(h),{"old",*NAMES})
        self.assertEqual(h["old"]({}),"preserved")
        self.assertIn("抽屉",h[NAMES[1]](self.query))
        self.assertEqual(self.tools,[{"name":"old"}])
        self.assertEqual(set(self.handlers),{"old"})
        current[0]=actor(room_id="next")
        self.assertNotIn("抽屉",h[NAMES[1]](self.query))
        other,handlers=self.bridge.registry(self.tools,self.handlers,lambda:current[0])
        self.assertEqual((other,handlers),(self.tools,self.handlers))
        self.assertRaises(Invalid,self.bridge.registry,tools,self.handlers,actor)
        self.assertRaises(Invalid,self.bridge.registry,self.tools,h,actor)

    def test_request_isolation_under_parallel_calls(self):
        def read(i):
            return self.fetch(actor if i%2 else lambda:actor(room_id="other"))
        before=self.book.v.checkpoint()
        with ThreadPoolExecutor(max_workers=6) as pool:
            for i,data in enumerate(pool.map(read,range(40))):
                if i%2:self.assertIn("抽屉",str(data))
                else:self.rejected(data)
        self.assertEqual(before,self.book.v.checkpoint())

    def test_unknown_commands_and_batch_never_fall_back(self):
        def no(*a):self.fail("unexpected call through to old tool")
        rpc=lambda p:self.bridge.rpc(p,previous=no,verify=actor)
        self.rejected(rpc(call("dieshi_fake"))["result"])
        notice=call(query="纸船")
        del notice["id"]
        self.assertIsNone(rpc(notice))
        self.assertIsNone(rpc([notice]))
        bad=rpc([call(query="纸船"),call("other")])
        self.assertEqual([e["error"]["code"] for e in bad],[-32602,-32602])
        self.assertNotIn("抽屉",str(bad))
        self.assertEqual(rpc(call(query="纸船")|{"token":"x"})["error"]["code"],-32602)
        self.assertEqual(rpc(call(query="纸船")|{"id":True})["error"]["code"],-32602)

    def test_other_rpc_and_immutability(self):
        previous=dict(id=42,result={"tools":self.tools,"otherTag":"keep"})
        rpc=lambda p:self.bridge.rpc(p,previous=lambda _:previous,verify=actor)
        request={"id":42,"jsonrpc":"2.0","method":"tools/list"}
        self.assertEqual(len(rpc(request)["result"]["tools"]),3)
        self.assertEqual(len(previous["result"]["tools"]),1)
        self.assertIs(previous,rpc(request|{"params":{"cursor":"second"}}))
        self.assertIs(previous,rpc(call("other")))
        self.assertIs(previous,rpc({"method":"initialize","id":43}))
        self.assertIs(previous,rpc([call("old")]))
        self.assertEqual(rpc(request)["result"]["otherTag"],"keep")
        previous["result"]["tools"].append({"name":NAMES[0]})
        self.assertEqual(rpc(request)["error"]["code"],-32602)

    def test_profile_loss_never_opens_an_empty_book(self):
        path=self.root/"missing"
        with self.assertRaises(Exception):House(path,resource=RESOURCE)
        self.assertFalse(path.exists())
        self.file.rename(self.root/"gone")
        self.assertFalse(self.bridge.tools(actor))
        self.rejected(self.fetch())
        self.assertFalse(self.file.exists())

    def test_replaced_profile_and_book_refused(self):
        data=self.file.read_bytes()
        self.file.rename(self.root/"old")
        self.file.write_bytes(data)
        self.file.chmod(0o600)
        self.rejected(self.fetch())
        bridge=House(self.book.home,resource=RESOURCE)
        self.book.home.rename(self.root/"original")
        other,_=fixture(self.root)
        self.addCleanup(other.close)
        confirm(other,"纸船在窗台。")
        self.assertEqual(bridge.tools(actor),[])
        self.rejected(bridge.call(NAMES[1],self.query,actor))

    def test_binding_file_validation(self):
        raw=self.file.read_text()
        d=json.loads(raw)
        for problem in ("{}",raw[:-1]+',"version":1}',"a"*4097,
                        json.dumps(d|{"version":True}),json.dumps(d|{"secret":"absent"}),
                        json.dumps(d|{"auth_method":"other"}),json.dumps(d|{"scope":"room.admin"}),
                        json.dumps(d|{"room_id":"*"})):
            self.file.write_text(problem)
            self.assertRaises((Invalid,ValueError),House,self.book.home,resource=RESOURCE)
        self.file.write_text(raw)
        self.file.chmod(0o644)
        self.assertRaises(Invalid,House,self.book.home,resource=RESOURCE)
        self.file.chmod(0o600)
        old=self.root/"moved"
        self.file.rename(old)
        self.file.symlink_to(old)
        self.assertRaises(Invalid,House,self.book.home,resource=RESOURCE)
