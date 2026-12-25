"""Two synthetic exercises. Does not read exports or open an existing data directory."""
from dataclasses import replace
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_core.import_review import Record,Grant,reconcile
from dieshi_core.ledger import Owner,Vault,hashed,Invalid
from dieshi_core.engine import Engine


def audit():
    grants={("sample","room-a","writer"):Grant("room-a",raw_read=True)}
    def lookup(origin):
        assert origin[:3]==("sample","room-a","session")
        return "user",hashed("source"+origin[3])
    def plan(rows,**options):
        return reconcile(rows,private_domains=("room-a","room-b","room-c"),grants=grants,
                         read_evidence=lookup,**options)
    def item(n):
        k=str(n)
        d=hashed("source"+k)
        return Record("sample","room-a" if n<4059 else "unassigned",k,"writer",
                      "direct" if n%4<2 else "summary",d if n%4<2 else hashed("summary"+k),
                      "session",k,"user",d if n%4 in (0,2) else "")
    sample=[item(i) for i in range(4079)]
    once,ledger,tombs=plan(sample)
    repeat,additional,_=plan(sample,previous=ledger,tombstones=tombs)
    assert once["counts"]["proposed"]==4059 and once["counts"]["isolated"]==20
    assert repeat["counts"]["skipped"]==4059 and not additional
    mix=[replace(sample[2],digest=hashed("changed")),replace(sample[4],deleted=True),sample[4],
         replace(sample[6],legacy_id=""),replace(sample[8],domain="shared"),sample[10],
         replace(sample[11],digest="not-a-digest"),replace(sample[0],domain="room-b")]
    compare,pend,marked=plan(mix,previous=ledger)
    assert not pend and compare["counts"]==dict(total=8,proposed=0,isolated=4,rejected=1,skipped=3)
    assert plan([sample[4]],tombstones=marked)[0]["reasons"]=={"deleted":1}
    return dict(first=once,second=repeat,edge=compare)


def clock_ms(samples):
    return dict(n=len(samples),median_ms=round(statistics.median(samples),3),
                p95_ms=round(sorted(samples)[int(.95*(len(samples)-1))],3),
                max_ms=round(max(samples),3))


def storage():
    with tempfile.TemporaryDirectory() as h:
        root=Path(h).resolve()
        cfg=dict(owner="fictional-owner",scope="private")
        v=Vault.create(root/"primary",**cfg)
        ui=Owner(v)
        def subject(n):return "图书"+str(n).zfill(5)
        def row(n):
            key=subject(n)
            return dict(subject=key,triggers=[key],event="sample"+str(n),source="source"+str(n),
                speaker="owner",mode="direct",facet="note",base=0,note=f"样书 {n} 放在浅色抽屉。")
        def seed(c,i):
            seq,seen=v._offer(c,**row(i))
            if not seen:ui._decide(c,seq,True,())
            return seq,seen
        try:
            with v.tx(True) as c:
                for i in range(400):seed(c,i)
                raise InterruptedError()
        except InterruptedError:
            pass
        assert v.checkpoint()==0 and not v.history()
        start=time.perf_counter()
        with v.tx(True) as c:
            for i in range(4079):seed(c,i)
        build=time.perf_counter()-start
        seq=v.checkpoint()
        assert len(v.history())==4079
        with v.tx(True) as c:
            for i in range(4079):
                assert seed(c,i)[1]
        assert v.checkpoint()==seq
        fresh=Vault(v.home,**cfg)
        e=Engine(fresh)
        w=e.bind(session="test",**cfg)
        durations=[]
        for i in random.Random(42).sample(range(4079),160):
            q=subject(i)+"放在哪儿"
            t=time.perf_counter()
            ticket,packet=w.prepare(q)
            assert packet["action"]=="replace" and row(i)["note"] in packet["block"]
            assert w.finish(ticket,q,"在浅色抽屉。")["status"]=="ready"
            durations.append((time.perf_counter()-t)*1000)
        assert not fresh.lookup("图书09999")["facts"]
        saved=fresh.snapshot(root/"backup")
        ui.suspend(42)
        assert not fresh.lookup(subject(41))["facts"] and saved.lookup(subject(41))["facts"]
        restored=saved.snapshot(root/"restored")
        assert restored.checkpoint()==seq and len(restored.history())==4079
        try:Vault(restored.home,owner="second",scope="private")
        except Invalid:pass
        else:raise AssertionError()
        return dict(records=4079,common_prefix=True,build_seconds=round(build,3),injected_rollback_after=400,
                    after_rollback=0,duplicate_writes=0,independent_restore=4079,wrong_binding_blocked=True,
                    engine_prepare_finish=clock_ms(durations))


if __name__=="__main__":
    print(json.dumps(dict(synthetic=True,existing_records_opened=0,reconciliation=audit(),
                          separate_storage=storage(),python=sys.version.split()[0]),indent=2))
