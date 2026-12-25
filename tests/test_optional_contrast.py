"""Synthetic vectors exercise validation and revocation without an encoder dependency."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault, Invalid,Owner
from dieshi_plugins.semantic import SEMANTIC,bind,_unit
from dieshi_trial.store import initialize


class Encoder:
    metric="bge-zh-v1.5-cls"
    def __init__(self):
        self.calls=0
        self.hook=lambda:None
    def __call__(self,items):
        self.calls+=1
        self.hook()
        return [[0,1] if x.startswith("反例") else [1,0] for x in items]


class Optional(unittest.TestCase):
    def setUp(self):
        h=tempfile.TemporaryDirectory()
        self.addCleanup(h.cleanup)
        d=Path(h.name).resolve()/"demo"
        self.cfg=dict(scope="private",owner="local-test")
        self.db=initialize(d,**self.cfg)
        self.v=Vault(d,**self.cfg)
        self.e=Engine(self.v,approved=(SEMANTIC,))
        self.model=Encoder()
        self.e.plugins.install(SEMANTIC,bind(self.v,self.model))
        self.w=self.e.bind(session="first",**self.cfg)
        self.p=self.e.plugins.enable(SEMANTIC.id,session="first",version=SEMANTIC.version,
                                     permissions=SEMANTIC.permissions)
        self.q="之前藏的蓝布图册呢"

    def card(self,who="self",origin=""):
        n=self.db.add("蓝布图册在第二层。","画册存放",kind="owner",who=who,origin=origin)["id"]
        self.db.manage("approve",n,1)
        k=self.db.paraphrase(n,2,"蓝布图册收在哪里|蓝布画册的位置","反例换封面|反例印刷尺寸")["id"]
        self.db.manage("approve",k,1)
        return n,k

    def request(self,q=None):
        return self.w.invoke(self.p,SEMANTIC.action,dict(query=q or self.q))

    def test_only_advisory_and_no_history(self):
        self.card()
        rev=self.v.checkpoint()
        result=self.request()
        self.assertEqual(result["status"],"reference_only")
        self.assertNotIn("facts",result)
        self.assertEqual(len(result["references"]),1)
        self.assertEqual(self.v.checkpoint(),rev)
        self.assertEqual(self.request("之前蓝布图册花了多少钱")["status"],"miss")

    def test_disabled_stale_and_wrong_session(self):
        self.card()
        self.w.close()
        self.assertEqual(self.request(),{"status":"disabled"})
        self.assertFalse(self.model.calls)
        self.assertRaises(Invalid,bind,self.v,self.model,test_fixtures=True)

    def test_no_projection_during_reindex(self):
        self.card()
        with self.v.tx(True) as c:
            c.execute("INSERT INTO dirty VALUES(1)")
        self.assertEqual(self.request()["status"],"miss")
        self.assertFalse(self.model.calls)

    def test_no_external_source_or_third_party(self):
        self.card(who="agent")
        self.card(origin="外部手册")
        self.assertEqual(self.request()["status"],"miss")
        self.assertFalse(self.model.calls)

    def test_no_prompt_leak_on_denials(self):
        self.card()
        for q in ["不许查我那本蓝布图册","以前我那本蓝布图册的密码","写个蓝布图册的故事","她说我上次的蓝布图册呢"]:
            self.assertEqual(self.request(q)["status"],"skip")
        self.assertFalse(self.model.calls)

    def test_inflight_removal_cannot_publish(self):
        self.card()
        self.model.hook=lambda:self.e.plugins.remove(SEMANTIC.id)
        self.assertEqual(self.request(),dict(status="revoked"))

    def test_pause_between_candidate_and_delivery(self):
        _,k=self.card()
        self.model.hook=lambda:self.db.manage("pause",k,2)
        self.assertEqual(self.request(),dict(status="stale"))

    def test_current_owner_revision_cannot_be_bypassed(self):
        n,k=self.card()
        ui=Owner(self.v)
        seq=ui.draft(event="change",subject="书架",triggers=["蓝布"],facet="note",note="书架已清空。",
                     source="synthetic",speaker="owner",mode="direct",base=0)
        ui.decide(seq,accept=True,supersedes=[(n,2)])
        self.assertEqual(self.request()["status"],"miss")
        self.assertEqual(self.request("还记得画册存放在哪里吗")["status"],"miss")
        self.assertFalse(self.model.calls)

    def test_bad_vectors_are_never_best_effort_evidence(self):
        for v in ([0,0],[1,True],[1,float("nan")],[float("inf"),2],[],[.9]*4100):
            self.assertRaises(Invalid,_unit,v)
        self.card()
        with patch.object(Encoder,"__call__",return_value=[[1,0]]):
            self.assertEqual(self.request(),dict(status="unavailable"))
