"""Independent SDK transport, two live readers, fictional owner and data only."""
import asyncio
import importlib.metadata
import json
from pathlib import Path
import tempfile
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
if len(sys.argv)>1:
    sys.path.append(sys.argv[1])
from mcp import ClientSession,StdioServerParameters,stdio_client
from dieshi_host.book import Book
from dieshi_host.reader import config


async def main():
    report={"sdk":importlib.metadata.version("mcp"),"cases":[]}
    def ok(cond,name):
        assert cond,name
        report["cases"].append(name)
    async def call(client,query):
        r=await client.call_tool("recall",dict(query=query))
        ok(not r.isError,"read")
        return json.loads(r.content[0].text)["block"]
    with tempfile.TemporaryDirectory() as h:
        p=Path(h).resolve()/"非日常 用户 试验"
        b=Book(p)
        def ui(op,**k):
            return b.act(dict(window=b.proof,op=op,**k))
        ui("create",confirmed=True)
        ui("helper",enabled=True)
        profile=config(p)["mcpServers"]["dieshi-personal"]
        if len(sys.argv)>2:
            profile["args"][3]=str(Path(sys.argv[2]).resolve())
        def transport():
            return stdio_client(StdioServerParameters(**profile))
        async with transport() as (r1,w1),transport() as (r2,w2):
            async with ClientSession(r1,w1) as first,ClientSession(r2,w2) as second:
                for client in (first,second):
                    info=await client.initialize()
                    ok(info.serverInfo.name=="dieshi-personal","isolated MCP reader")
                    report["protocol"]=info.protocolVersion
                    tools=(await client.list_tools()).tools
                    ok([t.name for t in tools]==["status","recall"],"exact inventory")
                    ok(all(t.annotations.readOnlyHint for t in tools),"read only annotations")
                    ok(not (await client.call_tool("status",{})).isError,"bound")
                q="我的称呼"
                ok(not await call(first,q),"empty")
                def preview(name):
                    return ui("preview",kind="sentence",sentence="以后叫我"+name+"。")["confirm"]["proposal"]
                def submit(prop):
                    return ui("decide",proposal=prop,yes=True)["accepted"]
                prop=preview("阿禾")
                ok(not await call(first,q),"draft hidden")
                ok(submit(prop),"owner confirmed")
                ok("阿禾" in await call(first,q),"approved")
                prop=preview("南风")
                ok("阿禾" in await call(second,q),"other reader retains previous while pending")
                seq=submit(prop)
                for c in (first,second):
                    v=await call(c,q)
                    ok("南风" in v and "阿禾" not in v and "locators" not in v,"fresh after replacement")
                ok(not await call(second,"在故事里写我的称呼"),"fiction")
                ok(not await call(first,"别查我的称呼"),"denied")
                ui("pause",id=seq,confirmed=True)
                ok(not await call(first,q),"suspension")
                ui("resume",id=seq,confirmed=True)
                ok("南风" in await call(second,q),"explicit resume")
                snap=b.v.checkpoint()
                for name,args in [("recall",dict(query=q,scope="work")),("confirm",{}),("propose",{}),
                                   ("history",{}),("recall",dict(query=q,area="资料"))]:
                    ok((await first.call_tool(name,args)).isError,"blocked "+name)
                ok(b.v.checkpoint()==snap,"no read side effects")
                ui("withdraw",id=seq,confirmed=True)
                ok(not await call(second,q),"withdrawn; no predecessor")
                ui("new")
                ok(not await call(first,q),"no cross-window resurrection")
        b.close()
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    asyncio.run(main())
