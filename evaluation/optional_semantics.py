"""Compare ordinary RC37 and an opt-in last-step reference on synthetic exercises."""
import argparse
import json
from pathlib import Path
import tempfile
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_trial.store import initialize
from dieshi_trial.practice import prepare
from dieshi_trial.bench import ids
from dieshi_core.ledger import Vault
from dieshi_core.engine import Engine
from dieshi_plugins.semantic import SEMANTIC,bind,mac_helper


def compare(cases,encode):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp).resolve()/"demo"
        config=dict(scope="private",owner="offline-pilot")
        db=initialize(path,**config)
        for k in prepare(db):
            db.manage('approve',k,1)
        v=Vault(path,**config)
        e=Engine(v,approved=(SEMANTIC,))
        e.plugins.install(SEMANTIC,bind(v,encode,test_fixtures=True))
        permit=e.plugins.enable(SEMANTIC.id,session="qa",permissions=SEMANTIC.permissions,
                                  version=SEMANTIC.version)
        w=e.bind(session="qa",**config)
        data=[]
        for i,(q,goal) in enumerate(cases,1):
            t=time.perf_counter()
            front=db.recall(q,ref='2030-04-03')
            old=ids(front)
            code="withheld"
            if front["state"]=="miss" and not front.get("decision") and not old:
                result=w.invoke(permit,SEMANTIC.action,dict(query=q))
                code=result["status"]
                found=ids(result)
            else:
                found=old
            target=[goal] if goal else []
            data.append(dict(n=i,expected=goal,before=old,got=found,status=code,ok=found==target,
                             ms=round(1000*(time.perf_counter()-t),2)))
        assert v.history()==[]
        return dict(total=len(data),ordinary=sum(d["before"]==([d["expected"]] if d["expected"] else []) for d in data),
                    with_references=sum(d["ok"] for d in data),unexpected=sum(bool(d["got"]) and not d["ok"] for d in data),
                    positive=sum(d["ok"] and bool(d["expected"]) for d in data),negative=sum(d["ok"] and not d["expected"] for d in data),
                    unavailable=sum(d["status"]=="unavailable" for d in data),rows=data)


if __name__=="__main__":
    arg=argparse.ArgumentParser()
    arg.add_argument("binary")
    arg.add_argument("--bge",action="store_true")
    arg.add_argument("files",nargs="+",type=Path)
    opts=arg.parse_args()
    if opts.bge:
        from dieshi_plugins.bge import LocalBGE
        encoder=LocalBGE(Path(opts.binary).resolve())
    else:
        encoder=mac_helper(Path(opts.binary).resolve())
    print(json.dumps({f.stem:compare(json.loads(f.read_text()),encoder) for f in opts.files},indent=2))
