"""All examples are fictitious. No model or network."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from dieshi_core.engine import Engine
from dieshi_core.ledger import Owner, Vault, Invalid
from dieshi_plugins.address import ADDRESS, suggest
from dieshi_plugins.library import LIBRARY, bind
from dieshi_trial.activity import ActivityPort
from dieshi_trial.port import MemoryPort
from dieshi_trial.runtime import Runtime
from dieshi_trial.store import initialize, Store
from dieshi_trial.rpc import tools, call
from dieshi_trial.setup import SOURCE, setup
from dieshi_trial.hermes import HermesBridge


class Example(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/"demo"
        self.name = dict(owner="offline-pilot", scope="private")
        setup(self.root)
        self.db = Store(self.root)
        self.v = Vault(self.root, **self.name)
        self.ui = Owner(self.v)
        self.mem = MemoryPort(self.db, "first", "test")

    def legacy(self, note="南星是我儿子。", tags="南星,那位队长", who="agent"):
        n = self.db.add(note, tags, kind="owner", who=who)["id"]
        self.db.manage("approve", n, 1)
        return n

    def draft(self, event="e1", **changes):
        return self.ui.draft(**(dict(event=event, subject="南星", facet="address",
                            note="南星是伙伴，直接称呼南星。", triggers=["南星","星船长"],
                            exclusions=["儿子","爹","父子","弟弟","爸爸","父母"],
                            speaker="owner", source="interaction-"+event,
                            mode="direct", base=0) | changes))

    def accept(self, **kw):
        n = self.draft(**kw)
        self.ui.decide(n, accept=True)
        return n

    def session(self):
        self.engine = Engine(self.v, approved=(ADDRESS,))
        return self.engine.bind(session="test", **self.name)


class EngineTest(Example):
    def test_isolated_kernel_no_plugins_and_reopen(self):
        path = self.root.parent/"kernel"
        path.mkdir()
        shutil.copytree(SOURCE/"dieshi_core",path/"dieshi_core")
        script = """
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault,Owner
root=Path(__file__).parent/'example'
args=dict(owner='test',scope='private')
v=Vault.create(root,**args)
o=Owner(v)
seq=o.draft(event='a',subject='书房',facet='item',speaker='owner',source='turn',
    mode='direct',note='纸船在书房。',triggers=['纸船'],base=0)
assert v.lookup('纸船')['state']=='miss'
o.decide(seq,accept=True)
v=Vault(root,**args)
eng=Engine(v)
w=eng.bind(session='second',**args)
ticket,p=w.prepare('纸船在哪')
assert '书房' in p['block']
assert w.finish(ticket,'纸船在哪','纸船在书房。')['status']=='ready'
assert not any(k.startswith(('dieshi_trial','dieshi_plugins','dieshi_host')) for k in sys.modules)
assert eng.plugins.status('second')==[]
print('core-only')
"""
        p = path/"run.py"
        p.write_text(script)
        self.assertEqual(subprocess.check_output([sys.executable,"-ISB",p],text=True).strip(),"core-only")
        self.assertIn("书房",Store(path/"example").recall("纸船")["facts"][0]["note"])

    def test_reopening_existing_does_not_mutate(self):
        data = (self.root/"pilot.sqlite").read_bytes()
        self.assertFalse(self.v.lookup("南星")["facts"])
        self.assertEqual(data,(self.root/"pilot.sqlite").read_bytes())

    def test_reject_wrong_principal(self):
        for args in [dict(owner="stranger",scope="private"),dict(owner="offline-pilot",scope="work")]:
            with self.assertRaises(Invalid):
                Vault(self.root,**args)
            with self.assertRaises(Invalid):
                Engine(self.v).bind(session="S",**args)

    def test_work_and_private(self):
        work = Vault.create(self.root.parent/"work",owner="office",scope="work")
        with self.assertRaises(Invalid):
            Owner(work).draft(event="A",subject="南星",facet="address",speaker="owner",
                              mode="direct",source="turn",note="南星。",triggers=["南星"],base=0)
        self.accept()
        self.assertEqual(work.lookup("南星")["state"],"miss")
        with self.assertRaises(Invalid):
            Engine(work, approved=(ADDRESS,)).plugins.install(ADDRESS,suggest)

    def test_ownership_and_no_fallback(self):
        self.accept()
        before = self.v.path
        self.root.rename(self.root.with_name("original"))
        Vault.create(self.root,**self.name)
        with self.assertRaises(Invalid):
            self.v.lookup("南星")
        self.assertTrue(before.exists())

    def test_optimistic_review_concurrent(self):
        ns = [self.draft("new"+str(i),note=f"南星的序号为{i}。") for i in range(3)]
        def commit(n):
            try:
                return self.ui.decide(n,accept=True)
            except Invalid:
                return None
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual(len([v for v in pool.map(commit,ns) if v]),1)
        self.assertEqual(len(self.v.lookup("南星")["facts"]),1)

    def test_no_repetition_no_changed_replay(self):
        n = self.draft()
        self.assertEqual(n,self.draft())
        with self.assertRaises(Invalid):
            self.draft(note="修改了的另一句。")
        self.ui.decide(n,accept=True)
        self.assertEqual(self.draft(),n)
        with self.assertRaises(Invalid):
            self.ui.decide(n,accept=True)

    def test_sources_do_not_become_self_testimony(self):
        for speaker, mode in [("assistant","direct"),("owner","quote"),("other","direct"),
                              ("owner","summary"),("owner","fiction"),("unknown","inference")]:
            n=self.draft(speaker+mode,speaker=speaker,mode=mode)
            with self.assertRaises(Invalid):
                self.ui.decide(n,accept=True)
            self.ui.decide(n,accept=False)
            self.assertFalse(self.v.lookup("南星")["facts"])
        self.assertEqual(len(self.v.history()),6)

    def test_no_model_approval_or_role_spoofing(self):
        data=dict(event="suggest",subject="南星",facet="address",note="旧表述",
                  triggers=["南星"],base=0)
        n=self.v.suggest(**data)
        with self.assertRaises(Invalid):
            self.ui.decide(n,accept=True)
        with self.assertRaises(Invalid):
            self.v.suggest(speaker="owner",**data)
        self.assertNotIn("decide",[r["name"] for r in tools(self.db,True)])

    def test_suspension_no_resurrection(self):
        self.legacy()
        n=self.accept()
        self.ui.suspend(n,withdraw=True)
        self.assertFalse(self.db.recall("南星是谁")["facts"])
        self.assertFalse(self.v.check_answer("南星","我的儿子"))
        self.assertEqual(self.v.history()[0]["state"],"retired")

    def test_current_replaces_old_across_windows(self):
        old=self.legacy()
        n=self.draft()
        self.ui.decide(n,accept=True,supersedes=[(old,2)])
        again=MemoryPort(Store(self.root),"new","test")
        for q in ["南星是谁","你和南星什么关系","给星船长写封信","南 星 今天怎么样","南星是你儿子吗"]:
            with self.subTest(q):
                self.assertIn("伙伴",again.before_reply(q)["block"])
                self.assertNotIn("儿子",again.before_reply(q)["block"])
        self.assertNotIn("儿子",str(self.db.recall("那位队长")))
        self.assertIn("儿子",self.db.cards()[0]["note"])  # owner history only
        self.assertFalse(self.v.check_answer("南星是谁","我 亲 儿，子呀"))
        self.assertTrue(self.v.check_answer("小树是谁","小树和他爸爸一起。"))
        self.assertFalse(self.v.check_answer("我们家","南星和我是父子。"))

    def test_preserve_other_facts(self):
        self.legacy("颜色为蓝色。","书包颜色","self")
        self.accept()
        self.assertIn("蓝色",str(self.db.recall("书包颜色")))

    def test_revision_and_scope(self):
        first=self.accept()
        pending=self.draft("second",base=first,note="新称呼用星河。",triggers=["星河"],exclusions=[])
        self.assertIn("伙伴",str(self.v.lookup("南星")))
        self.ui.decide(pending,accept=True)
        self.assertFalse(self.v.lookup("南星")["facts"])
        self.assertFalse(self.v.check_answer("星河","这是我儿子"))
        self.assertIn("新称呼",str(self.v.lookup("星河")))
        self.assertEqual([x["state"] for x in self.v.history()],["active","replaced"])

    def test_unrelated_window_and_controls(self):
        self.accept()
        for q in ["今天吃什么","不要查南星","不 查 南星","写小说提到南星","转述南星","假如南星在",
                  "截图里南星是谁","查作品：南星","南星的密码","南星\n第二句话"]:
            self.assertFalse(self.mem.before_reply(q)["block"],q)
        self.assertFalse(self.mem.before_reply("南星",sufficient=True)["block"])
        self.assertFalse(self.mem.before_reply("南星",need=False)["block"])
        self.assertFalse(MemoryPort(self.db,"test","cli",limit=4).before_reply("南星")["block"])

    def test_correction_stale_and_replay(self):
        n=self.accept()
        w=self.session()
        ticket,res=w.prepare("南星是谁")
        self.assertEqual(res["action"],"replace")
        self.accept(event="b",base=n,note="现在叫南星。")
        self.assertEqual(w.finish(ticket,"南星是谁","过去的说法")["status"],"stale")
        t,_=w.prepare("南星是谁")
        self.assertEqual(w.finish(t,"南星是谁","他是我儿子")["status"],"review")
        self.assertEqual(w.finish(t,"南星是谁","他是南星。")["status"],"stale")

    def test_mismatched_ticket_query(self):
        self.accept()
        w=self.session()
        ticket,_=w.prepare("南星是谁")
        self.assertEqual(w.finish(ticket,"甲乙是谁","我儿子")["status"],"stale")
        self.assertEqual(w.finish(ticket,"南星是谁","南星")["status"],"stale")

    def test_snapshot_and_restore(self):
        self.legacy()
        self.accept()
        b=self.v.snapshot(self.root.parent/"backup")
        r=b.snapshot(self.root.parent/"restored")
        self.assertEqual(self.v.history(),r.history())
        self.assertIn("伙伴",str(Store(r.home).recall("南星")))
        with self.assertRaises(FileExistsError):
            b.snapshot(r.home)

    def test_similar_alias_ambiguity(self):
        self.accept()
        self.accept(event="other",subject="小南星",triggers=["小南星"],note="小南星是另一位。")
        self.assertFalse(self.v.lookup("小南星是谁")["facts"])

    def test_runtime(self):
        self.accept()
        p=MemoryPort(self.db,"new","test",capture=True)
        out=Runtime(p).request([dict(role="user",content="给南星写封信")],
                               event="hello", session_id="new", platform="test")
        self.assertIn("伙伴",out["block"])
        self.assertFalse(self.db.cards())

    def test_host_slot_updates_during_turn(self):
        n=self.accept()
        bridge=HermesBridge(self.mem)
        bridge._legacy=False
        args=dict(session_id="first",platform="test",task_id="t",turn_id="u")
        bridge.before(**args,user_message="南星是谁")
        req=dict(messages=[dict(role="user",content="南星是谁")])
        self.assertIn("伙伴",str(bridge.request(**args,request=req)))
        self.accept(event="new",base=n,note="现在直接称南星。")
        two=bridge.request(**args,request=req)
        self.assertIn("现在直接",str(two))
        self.assertNotIn("伙伴",str(two))
        self.assertNotIn("伙伴",str(req))

    def test_cues_rechecked_at_dispatch(self):
        card=self.legacy("南星是我儿子。","队长",who="us")
        a=ActivityPort(self.db,"test",quiet=(0,0),cues={("room","trip"):(card,2,("春天",))})
        suggestion=a.suggest("room","春天啦",permitted=True)
        self.assertEqual(suggestion["reason"],"cue")
        a.plan("queued","trip",action="message",peer="room",reference=suggestion["reference"])
        self.accept()
        self.assertNotEqual(a.attempt("queued",permitted=True),"reserved")
        self.assertNotEqual(a.suggest("room","春天啦",permitted=True)["reason"],"cue")

    def test_mcp_two_processes(self):
        self.legacy()
        args=setup(self.root,existing=True)["mcpServers"]["dieshi"]
        def ask():
            lines=[
                {"id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}},
                {"method":"notifications/initialized"},
                {"id":2,"method":"tools/call","params":{"name":"recall","arguments":{"query":"南星是谁"}}}]
            data="".join(json.dumps(dict(jsonrpc="2.0",**o))+"\n" for o in lines)
            out=subprocess.check_output([args["command"],*args["args"]],text=True,input=data)
            return json.loads(out.splitlines()[-1])["result"]["content"][0]["text"]
        self.assertIn("儿子",ask())
        self.accept()
        self.assertIn("伙伴",ask())
        self.assertNotIn("儿子",ask())

    def test_identifier_regression(self):
        k=self.legacy("风铃编号为七号。","风铃编号",who="self")
        self.db.manage("correct",k,2,"风铃编号为八号。","风铃编号")
        for q in ["风铃几号","风铃 几号","风铃 编号","风铃　是 几号？","风铃 几号"]:
            self.assertIn("八号",self.mem.before_reply(q)["block"],q)
        for q in ["今天几号","风铃什么颜色","别 查 风铃 几号","红风铃 几号","风铃 几号送的"]:
            self.assertNotIn("八号",str(self.db.recall(q)),q)


class PluginTest(Example):
    def setUp(self):
        super().setUp()
        self.v2=replace(ADDRESS,version="1.1.0")
        self.engine=Engine(self.v,approved=(ADDRESS,self.v2,*LIBRARY))
        self.window=self.engine.bind(session="test",**self.name)
        self.registry=self.engine.plugins

    def enable(self, m=ADDRESS):
        return self.registry.enable(m.id,session="test",version=m.version,permissions=m.permissions)

    def propose(self, permit, text):
        return self.window.invoke(permit,ADDRESS.action,dict(text=text))

    def test_lifecycle_and_durability(self):
        self.registry.install(ADDRESS,suggest)
        self.assertFalse(self.registry.status("test")[0]["enabled"])
        p=self.enable()
        q="以后不要再叫南星亲儿子了"
        draft=self.propose(p,q)
        self.assertEqual(draft.pop("status"),"draft")
        self.assertFalse(self.v.history())
        self.accept(**draft)
        self.registry.disable(ADDRESS.id,session="test")
        self.assertEqual(self.propose(p,q)["status"],"disabled")
        p=self.enable()
        self.registry.install(self.v2,suggest,replace=True)
        self.assertEqual(self.propose(p,q)["status"],"disabled")
        p=self.enable(self.v2)
        self.registry.remove(self.v2.id)
        self.registry.install(ADDRESS,suggest)
        self.assertEqual(self.propose(p,q)["status"],"disabled")
        self.assertIn("南星",self.window.prepare("给南星写张卡片")[1]["block"])
        self.assertFalse(self.v.check_answer("南星是谁","我又当爹啦"))

    def test_grants_are_not_copied(self):
        self.registry.install(ADDRESS,suggest)
        p=self.enable()
        self.assertFalse(self.registry.valid(replace(p),"test"))
        self.assertFalse(self.registry.valid(p,"other"))
        with self.assertRaises(Invalid):
            self.window.invoke(p,ADDRESS.action,{"text":"x","url":"invented"})
        with self.assertRaises(Invalid):
            self.registry.enable(ADDRESS.id, session="test", version=ADDRESS.version,permissions=("all",))

    def test_manifest_and_revoke_while_running(self):
        with self.assertRaises(Invalid):
            self.registry.install(replace(ADDRESS,permissions=("work.write",)),suggest)
        def eject(data,valid):
            self.registry.remove(ADDRESS.id)
            return dict(text="stale")
        self.registry.install(ADDRESS,eject)
        self.assertEqual(self.propose(self.enable(),"南星"),dict(status="revoked"))
        self.assertFalse(self.registry.status("test"))

    def test_error_containment(self):
        def error(*args):
            raise RuntimeError("no diagnostic spill")
        self.registry.install(ADDRESS,error)
        self.assertEqual(self.propose(self.enable(),"secret"),dict(status="unavailable"))
        self.accept()
        self.assertIn("伙伴",str(self.v.lookup("南星")))

    def test_no_guessing_from_a_quote_or_pronoun(self):
        self.registry.install(ADDRESS,suggest)
        p=self.enable()
        for q in ["以后不许再这样说","他叫南星儿子","别叫他儿子","小说里别叫南星儿子",
                  "如果不要叫南星儿子","别人说，别叫南星儿子","别叫南星儿子？","别把南星和青禾叫作儿子"]:
            self.assertNotEqual(self.propose(p,q)["status"],"draft",q)
        for q in ["别再当南星的爹","不要再说南星是你的儿子","别叫南星你儿子","别再喊南星亲儿子了"]:
            self.assertEqual(self.propose(p,q)["subject"],"南星",q)

    def test_opt_in_perspectives(self):
        from dieshi_trial.lenses import demo
        demo(self.db)
        m=LIBRARY[0]
        self.registry.install(m,bind(m,self.v))
        p=self.enable(m)
        self.assertIn("灯亮了",self.window.invoke(p,m.action,dict(query="语言+关系"))["block"])
        self.registry.remove(m.id)
        self.assertEqual(self.window.invoke(p,m.action,dict(query="语言+关系"))["status"],"disabled")
