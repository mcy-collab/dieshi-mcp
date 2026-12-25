"""Author-designed transfer set. Do not mix with the old four-card development deck."""
from pathlib import Path
import sys
import json
import tempfile
import hashlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_trial.store import initialize
from dieshi_trial.bench import ids
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault
from dieshi_plugins.bge import LocalBGE
from dieshi_plugins.semantic import SEMANTIC,bind


def run(cards,encoder):
    with tempfile.TemporaryDirectory() as h:
        settings=dict(scope="private",owner="offline-synthetic")
        root=Path(h).resolve()/"synthetic"
        db=initialize(root,**settings)
        for k,r in enumerate(cards,1):
            n=db.add(r["note"],r["tag"],kind="owner",who="self")["id"]
            assert k==n
            db.manage("approve",n,1)
        for k,r in enumerate(cards,1):
            n=db.paraphrase(k,2,r["yes"],r["no"])["id"]
            db.manage("approve",n,1)
        v=Vault(root,**settings)
        e=Engine(v,approved=(SEMANTIC,))
        e.plugins.install(SEMANTIC,bind(v,encoder))
        permit=e.plugins.enable(SEMANTIC.id,session="qa",permissions=SEMANTIC.permissions,
                                  version=SEMANTIC.version)
        w=e.bind(session="qa",**settings)
        rows=[]
        for i,r in enumerate(cards,1):
            for key in ("find","skip"):
                for j,q in enumerate(r[key]):
                    target=[i] if key=="find" else []
                    base=db.recall(q,ref="2030-04-03")
                    plain=ids(base)
                    result=plain
                    status="ordinary"
                    if base["state"]=="miss" and not base.get("decision") and not plain:
                        candidate=w.invoke(permit,SEMANTIC.action,dict(query=q))
                        status=candidate["status"]
                        assert status!="unavailable"
                        result=ids(candidate)
                    rows.append(dict(item=i,set=key,n=j+1,expected=target,ordinary=plain,
                            got=result,status=status,ok=result==target))
        return dict(total=len(rows),ordinary=sum(x["ordinary"]==x["expected"] for x in rows),
               with_references=sum(x["ok"] for x in rows),
               positive=sum(x["ok"] and x["set"]=="find" for x in rows),
               negative=sum(x["ok"] and x["set"]=="skip" for x in rows),
               wrong_ordinary=sum(bool(x["ordinary"]) and x["ordinary"]!=x["expected"] for x in rows),
               wrong_added=sum(bool(x["got"]) and not x["ok"] and not x["ordinary"] for x in rows),rows=rows)


if __name__=="__main__":
    path=Path(__file__).with_suffix(".json")
    result=run(json.loads(path.read_text()),LocalBGE(Path(sys.argv[1]).resolve()))
    result["source"]=hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps(result,indent=2))
