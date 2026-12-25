"""Independent owner, component, recall and handoff scenarios. No remote calls."""
import json
from pathlib import Path
import tempfile
import unittest

from dieshi_core.engine import Engine
from dieshi_core.ledger import Invalid, Owner, Vault
from dieshi_host.catalog import BUNDLED, catalog
from dieshi_host.demo import Desk
from dieshi_host.review import Review
from dieshi_plugins.address import nickname, suggest
from dieshi_plugins.library import LIBRARY, bind
from dieshi_trial.store import initialize


class Reader(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name).resolve()/"example"
        self.cfg=dict(owner="sample-reader",scope="private")
        self.db=initialize(self.path,**self.cfg)
        self.v=Vault(self.path,**self.cfg)
        self.ui=Review(self.v,session="morning")
        self.e=Engine(self.v,approved=BUNDLED)
        self.w=self.e.bind(session="morning",**self.cfg)

    def commit(self,event,draft):
        p=self.ui.present(event,draft)
        return self.ui.decide(p["proposal"],confirmed=True)

    def partner(self):
        self.commit("main",suggest(dict(text="南星是我的搭档，别再叫他儿子。"),lambda:True))

    def test_literal_rules_remain_after_reopening_without_extensions(self):
        self.partner()
        vault=Vault(self.path,**self.cfg)
        w=Engine(vault).bind(session="again",**self.cfg)
        q="给南星写个欢迎卡"
        for answer in ("他是我的崽。","南星是我 家 的 小 孩。","他是我的親兒子！","我是他父親。",
                       "是他自己講的呀。","南星自己说的。","她亲口说的。","他是我养大的崽。"):
            t,slot=w.prepare(q)
            self.assertIn("搭档",slot["block"])
            self.assertNotIn("崽",slot["block"])
            self.assertLessEqual(len(slot["block"].encode()),1200)
            self.assertEqual(w.finish(t,q,answer),dict(status="review"),answer)

    def test_affection_for_someone_else_does_not_change_the_subject(self):
        self.partner()
        for a in ("南星是你的搭档，那只小水獭是我的崽。","你说南星是你搭档，小猫是我家孩子。",
                  "那句话是我说错的，不能算到南星头上。","你说的是南星。另一个叫阿云。",
                  "南星和小海豚一起看书了。"):
            self.assertTrue(self.v.check_answer("南星在吗？",a),a)
        self.assertTrue(self.v.check_answer("谈谈小海豚","她是我的崽。"))
        self.assertFalse(self.v.check_answer("南星在吗？","南星说过自己是你的同事。"))

    def test_small_subject_affectionate_term_is_scoped(self):
        d=suggest(dict(text="海棠是我搭档，不许再喊他你的崽。"),lambda:True)
        self.assertEqual(d["subject"],"海棠")
        self.assertNotIn("崽",d["exclusions"])
        self.commit("pair",d)
        self.assertTrue(self.v.check_answer("海棠是谁","海棠是你的搭档。小企鹅是我的崽。"))
        self.assertFalse(self.v.check_answer("海棠是谁","他是我的崽。"))
        self.assertFalse(self.v.check_answer("海棠呢","海棠崽，早。"))

    def test_expansion_is_checked_before_review_and_bounded(self):
        from dieshi_plugins.address import KIN, address_terms
        from dieshi_core.ledger import tokens
        for term in KIN:
            parts=address_terms("海棠",term)
            self.assertLessEqual(len(parts),320)
            self.assertLessEqual(len(tokens(parts,1,reviewed=True)),len(parts))
            self.assertRaises(Invalid,tokens,parts,1)
        self.assertRaises(Invalid,tokens,["过量"]*321,1,reviewed=True)
        self.assertRaises(Invalid,tokens,["超量"]*17,2,reviewed=True)
        d=suggest(dict(text="海棠是我搭档，不许再喊他儿子。"),lambda:True)
        d["exclusions"]=["过量"]*321
        self.assertRaises(Invalid,self.ui.present,"over",d)
        self.assertIsNone(self.ui.pending)
        self.assertFalse(self.v.history())

    def test_cancelled_source_review_is_not_a_fact(self):
        d=suggest(dict(text="清风是我的同事，不要再喊他亲儿子。"),lambda:True)
        p=self.ui.present("decline",d)
        self.assertIn("清风自己讲的",p["exclusions"])
        self.assertFalse(self.v.history())
        self.ui.decide(p["proposal"],confirmed=False)
        self.assertFalse(self.v.history())
        self.assertTrue(self.v.check_answer("清风呢","是他自己讲的。"))

    def test_return_to_a_previous_name_only_after_explicit_acceptance(self):
        for i,name in enumerate(("船长","阿禾","阿钰")):
            self.commit(str(i),nickname(name))
        p=self.ui.present("four",nickname("船长"))
        self.assertEqual(p["reinstate"],"船长")
        self.assertFalse(self.v.check_answer("你叫我什么","船长"))
        self.ui.decide(p["proposal"],confirmed=False)
        self.assertFalse(self.v.check_answer("你叫我什么","船长"))
        self.commit("five",nickname("船长"))
        self.assertIn("船长",str(self.v.lookup("你叫我什么")))
        self.assertTrue(self.v.check_answer("我的称呼","船长，早上好。"))
        for old in ("阿禾","阿钰"):
            self.assertFalse(self.v.check_answer("我的称呼",old))
        self.commit("six",nickname("阿禾"))
        self.assertFalse(self.v.check_answer("我的称呼","船长"))
        self.assertTrue(self.v.check_answer("我的称呼","阿禾"))
        self.assertEqual(len(self.v.history()),5)

    def test_no_proposal_role_bypass(self):
        self.commit("first",nickname("阿禾","船长"))
        d=nickname("船长")
        d.pop("status")
        d.pop("exclusions")
        with self.assertRaises(Invalid):
            self.v.suggest(event="fake",base=1,reinstate="船长",**d)
        with self.assertRaises(Invalid):
            Owner(self.v).draft(event="fake",source="quote",speaker="other",mode="quote",
                                base=1,reinstate="船长",**d)
        self.assertEqual(len(self.v.history()),1)

    def test_same_proposal_cannot_be_approved_in_second_window(self):
        token=self.ui.present("a",nickname("阿禾"))["proposal"]
        other=Review(self.v,session="afternoon")
        with self.assertRaises(Invalid):
            other.decide(token,confirmed=True)
        other.decide(other.present("b",nickname("阿容"))["proposal"],confirmed=True)
        with self.assertRaises(Invalid):
            self.ui.decide(token,confirmed=True)
        self.assertEqual(len(self.v.history()),1)

    def test_ownership_expiry_and_quote(self):
        transient=Review(self.v,session="expired",clock=lambda:1)
        p=transient.present("s",nickname("木槿"))
        transient.clock=lambda:302
        with self.assertRaises(Invalid):
            transient.decide(p["proposal"],confirmed=True)
        for text in ("她说「以后叫我木槿」","故事里以后叫我木槿","如果以后叫我木槿","截图里说以后叫我木槿"):
            self.assertNotEqual(suggest({"text":text},lambda:True)["status"],"draft")
        self.assertEqual(self.v.history(),[])

    def test_pronoun_only_veto_does_not_retrieve_or_travel(self):
        self.partner()
        q="南星是谁？"
        for a in ("他是我亲儿子。","他自称是你搭档","他说自己是你的队友。","他自己说他是我儿子。"):
            t,slot=self.w.prepare(q)
            self.assertIn("搭档",slot["block"])
            self.assertEqual(self.w.finish(t,q,"你说南星是你的搭档。")["status"],"ready")
            follow="那他呢？"
            t,slot=self.w.prepare(follow)
            self.assertFalse(slot["block"])
            self.assertEqual(self.w.finish(t,follow,a),{"status":"review"})
            other=self.e.bind(session="other",**self.cfg)
            t,_=other.prepare("那他呢？")
            self.assertEqual(other.finish(t,follow,"他和他爸爸在院子里。")["status"],"ready")

    def test_veto_follows_one_turn_and_denial_clears(self):
        self.partner()
        for middle in ("不要读记忆","绿茶怎么泡？","我在写故事"):
            t,_=self.w.prepare("南星")
            self.w.finish(t,"南星","你确认他是搭档。")
            t,_=self.w.prepare(middle)
            if t:self.w.finish(t,middle,"好。")
            t,_=self.w.prepare("他呢")
            self.assertEqual(self.w.finish(t,"他呢","他和他爸爸到了。")["status"],"ready")

    def test_unrelated_third_person_does_not_restore_stale_notes(self):
        self.partner()
        for q,a in (("写个南星的故事","南星是我儿子。"),
                    ("给南星写台词","他亲口说过呀。"),
                    ("转述南星","我和南星是父子。")):
            t,slot=self.w.prepare(q)
            self.assertFalse(slot["block"])
            self.assertEqual(self.w.finish(t,q,a),{"status":"review"})
        self.assertTrue(self.v.check_answer("北斗呢","北斗和爸爸到了。"))

    def test_daily_migration_compatibility(self):
        n=self.db.add("风铃的编号是八。","风铃编号",kind="owner",who="self")["id"]
        self.db.manage("approve",n,1)
        for q in ("风铃 几号","风铃 是 几号","风铃 编号","风铃编号是什么？"):
            self.assertIn("八",str(self.v.lookup(q)),q)
        for q in ("妈妈的风铃编号","去年风铃编号","故事里的风铃编号","不要提风铃编号"):
            self.assertFalse(self.v.lookup(q)["facts"])
        self.db.manage("remove",n,2)
        self.assertFalse(self.v.lookup("风铃几号")["facts"])

    def test_explicit_tag_still_requires_right_object_and_intent(self):
        n=self.db.add("展览馆旁的蓝门要往里推。","蓝门",kind="owner",who="self")["id"]
        self.db.manage("approve",n,1)
        self.assertTrue(self.db.recall("展览馆的蓝门怎么开")["facts"])
        for q in ("体育场的蓝门怎么开","小学里故事中的蓝门怎么开","蓝门几点开放"):
            self.assertFalse(self.db.recall(q)["facts"],q)

    def test_checked_catalog(self):
        published=json.loads((Path(__file__).parent.parent/"dieshi_host"/"catalog.json").read_text())
        self.assertEqual(published,catalog())
        self.assertEqual(len({m.id for m in BUNDLED}),9)
        self.assertTrue(all(not r["defaultEnabled"] and not r["distribution"]["containsExecutable"]
                            and r["scope"]=="private" for r in published["plugins"]))
        self.assertFalse(self.e.plugins.status("morning"))

    def invoke(self,name,q):
        m=next(x for x in LIBRARY if x.id=="dieshi."+name)
        registry=self.e.plugins
        registry.install(m,bind(m,self.v))
        permit=registry.enable(m.id,session="morning",permissions=m.permissions,version=m.version)
        result=self.w.invoke(permit,m.action,dict(query=q))
        self.assertTrue(result.get("block"),(q,result))
        self.assertEqual(self.w.invoke(permit,m.action,dict(query="不要查"+q))["status"],"skip")
        registry.remove(m.id)
        self.assertEqual(self.w.invoke(permit,m.action,dict(query=q))["status"],"disabled")
        return result["block"]

    def test_course_and_methods(self):
        from dieshi_trial.crosswalk import ready
        ready(self.db)
        self.assertIn("连续绘图 1.0",self.invoke("course","红线跨屏"))
        self.assertIn("平移",self.invoke("practice","如何把实验台换了原点后同一个点的位置算出，只有平移？"))

    def test_story_and_document(self):
        from dieshi_trial import reading
        reading.ingest(self.db,"蓝晒纸曝光后用清水漂洗。","笔记 v1")
        self.db.manage("approve",1,1)
        self.assertIn("漂洗",self.invoke("reading","蓝晒纸"))
        k=self.db.add("灯塔住着一只海鸟。","灯塔",lane="story",kind="owner",who="self",origin="短篇初稿")["id"]
        self.db.manage("approve",k,1)
        self.assertIn("海鸟",self.invoke("story","灯塔"))
        self.assertFalse(self.v.lookup("灯塔")["facts"])

    def test_reflection_requires_explicit_request(self):
        from dieshi_trial.studio import seed_studio
        seed_studio(self.db)
        self.assertIn("reference_only",self.invoke("reflection","我对亲密关系和个人空间有什么看法？"))

    def test_desk_press_twice_and_restore(self):
        demo=Desk(self.path.parent/"private-sample")
        def go(op,**data):return demo.act(dict(window=1,op=op,**data))
        for name in ("阿禾","船长"):
            proposal=go("direct",text=name)["confirm"]["proposal"]
            self.assertTrue(go("decide",yes=True,proposal=proposal)["accepted"])
            with self.assertRaises(Invalid):
                go("decide",yes=True,proposal=proposal)
        self.assertIn("船长",go("say",text="你叫我什么")["latest"]["reply"])
        self.assertEqual(len(demo.vault.history()),3)
