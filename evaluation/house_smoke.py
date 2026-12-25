"""Exercise the actual bridge against one fake authenticated principal and local disposable book."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from dieshi_host.book import Book
from dieshi_host.house import House, PROFILE, SCOPE, NAMES

RESOURCE="https://house.example/mcp"
EXAMPLE=dict(grant_id="sample-only",room_id="demo-room",client_source="example-app",
             default_actor_id="demo-reader",auth_method="bearer")


def actor(**overrides):
    data=dict(EXAMPLE,allowed_actors=("demo-reader",),scopes=("home.read",SCOPE))
    return SimpleNamespace(**(data|overrides))


def call(name="dieshi_recall",**arguments):
    return {"jsonrpc":"2.0","id":43,"method":"tools/call",
            "params":{"name":name,"arguments":arguments}}


def ui(book,op,**kw):
    return book.act(dict(op=op,window=book.proof,**kw))


def confirm(book,note):
    p=ui(book,"preview",kind="direct",subject="纸船",note=note)["confirm"]
    ui(book,"decide",proposal=p["proposal"],yes=True)
    return book.v.history("纸船")[0]["seq"]


def fixture(root):
    # This helper NEVER targets an existing book, nor accepts a custom path via CLI.
    path=root/"fictitious"
    assert not path.exists()
    b=Book(path)
    ui(b,"create",confirmed=True)
    p=path/PROFILE
    with p.open("x") as f:
        p.chmod(0o600)
        json.dump(dict(version=1,resource=RESOURCE,scope=SCOPE,**EXAMPLE),f)
    return b,House(path,resource=RESOURCE)


def main():
    report={"temporary_book":True,"authentication":"synthetic","production_writes":0,"checks":[]}
    def ok(cond,label):
        if not cond:
            raise RuntimeError(label)
        report["checks"].append(label)
    with tempfile.TemporaryDirectory() as d:
        b,bridge=fixture(Path(d).resolve())
        try:
            def prev(x):
                if x["method"]=="tools/list":
                    return dict(jsonrpc="2.0",id=x["id"],result={"tools":[{"name":"existing"}]})
                raise AssertionError("unexpected fallback")
            def read(x,verify=actor):
                r=bridge.rpc(x,verify=verify,previous=prev)["result"]
                return {} if r["isError"] else json.loads(r["content"][0]["text"])
            listing=dict(method="tools/list",jsonrpc="2.0",id=4)
            names=lambda verify:[s["name"] for s in bridge.rpc(listing,verify=verify,previous=prev)["result"]["tools"]]
            ok(names(actor)==["existing",*NAMES],"existing plus two reads")
            ok(names(lambda:actor(scopes=("home.read",)))==["existing"],"explicit scope required")
            ok(read(call("dieshi_status"))=={"bound":True,"readOnly":True},"no private status")
            q=call(query="纸船")
            ok(read(q)["block"]=="","empty")
            confirm(b,"纸船放在书架。")
            ok("书架" in read(q)["block"],"first")
            seq=confirm(b,"纸船放在窗台。")
            ok("窗台" in read(q)["block"] and "书架" not in read(q)["block"],"revised")
            ok(read(call(query="别查纸船"))["block"]=="","opt out")
            ok(read(call(query="在故事里写纸船"))["block"]=="","fiction")
            ok(not read(q,lambda:actor(room_id="other")),"wrong room")
            ok(not read(call(query="纸船",owner="spoof")),"no caller identity")
            ok(not read(call("dieshi_save",text="x")),"no write tool")
            before=b.v.checkpoint()
            ok(all(read(q)["action"]=="replace" for _ in range(3)) and b.v.checkpoint()==before,"no side effects")
            ui(b,"pause",confirmed=True,id=seq)
            ok(read(q)["block"]=="","paused")
            ui(b,"resume",confirmed=True,id=seq)
            ok("窗台" in read(q)["block"],"resumed")
            ui(b,"withdraw",confirmed=True,id=seq)
            ok(read(q)["block"]=="","withdrawn without revival")
            (b.home/PROFILE).rename(b.home/"disabled")
            ok(names(actor)==["existing"] and not read(q),"revoke with previous tools intact")
        finally:
            b.close()
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
