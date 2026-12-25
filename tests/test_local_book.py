from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from dieshi_core.basis import incompatible
from dieshi_core.import_review import Grant,Record,reconcile
from dieshi_core.ledger import Invalid,Vault,hashed
from dieshi_host.book import Book
from dieshi_host.reader import Reader,PERSONAL
from dieshi_trial.review import route


class ReviewSources(unittest.TestCase):
    def setUp(self):
        self.row=Record("source","one","123","client","direct",hashed("news"),"window","message","user",hashed("news"))
        self.grants={("source","one","client"):Grant("one",raw_read=True)}
        self.evidence={("source","one","window","message"):("user",hashed("news"))}

    def review(self,rows,**k):
        return reconcile(rows,private_domains=("one","two","three"),grants=self.grants,
                         read_evidence=self.evidence.get,**k)

    def test_domain_and_actor_checks(self):
        for d in ("two","three","shared","unassigned","untrusted"):
            self.assertEqual(self.review([replace(self.row,domain=d)])[0]["counts"]["isolated"],1)
        self.assertEqual(self.review([replace(self.row,client="new")])[0]["counts"]["isolated"],1)
        self.grants["source","one","client"]=Grant("shared",share=True)
        self.assertEqual(self.review([self.row])[0]["counts"]["isolated"],1)

    def test_no_visibility_escalation_or_cross_domain_dedup(self):
        sample=[replace(self.row,domain=d) for d in ("one","two","three","shared","unassigned")]
        for d in ("two","three","shared","unassigned"):
            self.grants["source",d,"client"]=Grant(d)
        result,items,_=self.review(sample)
        self.assertEqual(len(items),3)
        self.assertEqual(result["counts"]["isolated"],2)
        self.grants["source","shared","client"]=Grant("shared",share=True)
        result,items,_=self.review(sample)
        self.assertEqual(len(items),4)
        self.assertEqual(result["provenance"],{"exact":1,"unavailable":3})
        self.assertNotIn("message",str(result))

    def test_source_reference_not_speaker_confirmation(self):
        self.assertEqual(self.review([self.row])[0]["provenance"],{"exact":1})
        for d in (dict(message="other"),dict(session="other"),dict(speaker="assistant"),
                  dict(digest=hashed("other")),dict(source_digest=hashed("other"))):
            self.assertEqual(self.review([replace(self.row,**d)])[0]["provenance"],{"unverified":1})
        self.assertEqual(self.review([replace(self.row,kind="inference")])[0]["provenance"],
                         {"derived_with_source":1})

    def test_consistent_key_different_text_never_overwrites(self):
        changed=replace(self.row,digest=hashed("changed"))
        totals,add,_=self.review([changed,self.row])
        self.assertFalse(add)
        self.assertEqual(totals["counts"]["isolated"],2)
        first,prior,_=self.review([self.row,self.row])
        self.assertEqual(first["reasons"]["identical"],1)
        self.assertFalse(self.review([changed],previous=prior)[1])
        self.assertEqual(self.review([self.row],previous=prior)[0]["counts"]["skipped"],1)

    def test_old_deletions_win_in_any_order(self):
        deletion=replace(self.row,deleted=True,digest="")
        for records in ([self.row,deletion],[deletion,self.row]):
            _,proposed,dead=self.review(records)
            self.assertFalse(proposed)
            self.assertFalse(self.review([self.row],tombstones=dead)[1])
        result=self.review([replace(self.row,legacy_id=""),replace(self.row,client="invalid value")])[0]
        self.assertEqual(result["counts"]["isolated"],1)
        self.assertEqual(result["counts"]["rejected"],1)

    def test_request_must_have_a_matching_attribute(self):
        for q,a,b in [("书包花了多少钱","书包在柜子里","花了六十元"),
                      ("哪个型号的相机","相机上周借给小李了","相机的型号是 A5"),
                      ("隔壁门店营业时间","门店在巷子里","九点开门"),
                      ("谁来修的","相机拿来拍星星","陈师傅负责维修")]:
            self.assertTrue(incompatible(q,a))
            self.assertFalse(incompatible(q,b))
        self.assertFalse(incompatible("跟楼下商量什么","别吵醒楼下"))

    def test_personal_review_extensions_are_bounded(self):
        for q in ["在我心里的牵挂和自由能否并存？","我想被关心，也想自己选方向，你觉得我是怎么想的？"]:
            self.assertIs(route(q),True)
        for q in ["我想被关心，也想自己选方向，带我去太湖吧","我眼里的爱和自由，能不能聊到一块儿？别读资料",
                  "写作文谈谈我眼里的爱和自由能不能并存","如果我想自己选路，又想有人在身边，你觉得我怎么想的？"]:
            self.assertIsNot(route(q),True)

    def test_reference_path_also_needs_support(self):
        from dieshi_trial.logic import daily_conflict
        for via in ("body","tags","examples","centroid","contrast"):
            for key in ("facts","references"):
                packet={key:[dict(note="车棚里有两架自行车。",via=via)]}
                self.assertTrue(daily_conflict("自行车是谁修的？",packet))
                packet[key][0]["note"]="自行车由林师傅修好。"
                self.assertFalse(daily_conflict("自行车是谁修的？",packet))


class Personal(unittest.TestCase):
    def setUp(self):
        h=tempfile.TemporaryDirectory()
        self.addCleanup(h.cleanup)
        self.root=Path(h.name).resolve()
        self.home=self.root/"sample"
        self.ref="Work:00000000-0000-0000-0000-000000000001:00000000-0000-0000-0000-000000000002"
        self.hint=self.root/"draft.json"
        self.hint.write_text(json.dumps(dict(subject="南星",relation="搭档",exclude="儿子",references=[self.ref])))
        self.b=Book(self.home,self.hint)
        self.addCleanup(self.b.close)

    def go(self,op,**d):return self.b.act(dict(op=op,window=self.b.proof,**d))
    def create(self):
        self.go("create",confirmed=True)
        self.go("helper",enabled=True)

    def confirm(self,**d):
        p=self.go("preview",**d)["confirm"]
        return self.go("decide",proposal=p["proposal"],yes=True)["accepted"]

    def test_no_default_creation_and_no_sample(self):
        self.assertFalse(self.go("state")["ready"])
        self.assertRaises(Invalid,Reader,self.home)
        self.assertRaises(Invalid,self.go,"create",confirmed=1)
        self.assertFalse(self.home.exists())
        self.create()
        self.assertEqual(self.go("state")["rows"],[])
        self.assertRaises(Invalid,self.go,"create",confirmed=True)

    def test_hint_visible_after_other_fact_but_never_confirmed_by_machine(self):
        self.create()
        self.confirm(kind="direct",subject="木盒",note="木盒在桌上。")
        self.assertTrue(self.go("state")["suggested"])
        prop=self.go("preview",kind="hint")["confirm"]
        self.assertNotIn("南星",str(self.go("state")))
        self.assertEqual(len(self.b.v.history()),1)
        self.go("decide",proposal=prop["proposal"],yes=True)
        self.assertFalse(self.go("state")["suggested"])
        self.assertEqual(self.b.v.history("南星")[0]["locators"],[self.ref])
        window=Reader(self.home)
        result=window.call("recall",dict(query="南星"))
        self.assertIn("搭档",str(result))
        self.assertNotIn(self.ref,str(result))
        self.assertNotIn("亲儿",str(result))

    def test_edited_or_unavailable_hint_no_authority(self):
        self.hint.write_text('{"exec":"untrusted"}')
        self.create()
        self.assertFalse(self.go("state")["suggested"])
        self.assertRaises(Invalid,self.go,"preview",kind="hint")
        self.confirm(kind="direct",subject="花园灯",note="花园灯用一节电池。")
        self.assertEqual(len(self.b.v.history()),1)

    def test_change_in_another_window_invalidates_proposal(self):
        self.create()
        prop=self.go("preview",kind="hint")["confirm"]
        v=Book(self.home)
        v.act(dict(window=v.proof,op="preview",kind="direct",subject="背包",note="背包是灰色的。"))
        v.act(dict(window=v.proof,op="decide",proposal=v.ui.pending.id,yes=True))
        self.assertRaises(Invalid,self.go,"decide",proposal=prop["proposal"],yes=True)
        self.assertEqual(len(self.b.v.history()),1)
        v.close()

    def test_revoke_and_no_implicit_trust_across_windows(self):
        self.create()
        p=self.go("preview",kind="hint")["confirm"]
        self.go("helper",enabled=False)
        self.assertRaises(Invalid,self.go,"decide",proposal=p["proposal"],yes=True)
        old=self.b.proof
        self.go("new")
        self.assertRaises(Invalid,self.b.act,dict(op="helper",enabled=True,window=old))
        self.assertRaises(Invalid,self.go,"preview",kind="hint")
        self.assertFalse(self.go("state")["rows"])

    def test_backup_copies_locators_and_independent_pause(self):
        self.create()
        k=self.confirm(kind="hint")
        self.go("pause",id=k,confirmed=True)
        backup=self.go("backup")["backup"]
        snap=Vault(backup,**PERSONAL)
        self.assertEqual(snap.history()[0]["locators"],[self.ref])
        self.assertFalse(snap.lookup("南星")["facts"])
        self.go("resume",id=k,confirmed=True)
        self.assertTrue(self.b.v.lookup("南星")["facts"])
        self.assertFalse(snap.lookup("南星")["facts"])
        self.go("withdraw",id=k,confirmed=True)
        self.assertRaises(Invalid,self.go,"resume",id=k,confirmed=True)

    def test_personal_mcp_unknown_operations_and_replay(self):
        self.create()
        reader=Reader(self.home)
        for name,d in (("remember",{}),("approve",{}),("recall",{"query":"花园","area":"学习"}),
                       ("recall",{"query":"花"*161}),("status",{"owner":"offline-pilot"})):
            with self.assertRaises(Invalid):
                reader.call(name,d)
        request=dict(jsonrpc="2.0",method="tools/list",id=7)
        self.assertIn("error",reader.receive(request))
        hello=dict(request,method="initialize",params={"protocolVersion":"2025-11-25"})
        self.assertIn("result",reader.receive(hello))
        reader.receive(dict(jsonrpc="2.0",method="notifications/initialized"))
        self.assertIn("error",reader.receive(hello))
        self.assertEqual(len(reader.receive(request)["result"]["tools"]),2)
