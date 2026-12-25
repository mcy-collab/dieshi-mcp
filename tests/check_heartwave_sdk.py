"""Exercise the real command and MCP SDK with a separate, local stand-in.

No account, target service, model, install or persistent file. All events are
authored by the test and never accepted by a real provider.
"""
import asyncio
from datetime import datetime,timezone
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.append(sys.argv[1])
from mcp import ClientSession,StdioServerParameters,stdio_client
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault
from dieshi_host.official import Official
from dieshi_host.mcp_heartwave import MCPHeartwave
from dieshi_host.relay import local_receiver
from dieshi_plugins.heartwave import KINDS, event_key
from dieshi_plugins.official import HEARTWAVE


def simulated():
    from mcp.server.fastmcp import FastMCP
    service=FastMCP("stand-in-only",log_level="ERROR")
    observed={}
    calls=[]
    @service.tool()
    def fixture_interaction_snapshot()->str:
        calls.append("snapshot")
        at=max(observed.values(),default=time.time()-100)
        return json.dumps(dict(agent="示例状态",revision=21+2*len(observed),
            consciousness="awake" if observed else "sleeping",
            lastConversationAt=datetime.fromtimestamp(at,timezone.utc).isoformat()))
    @service.tool()
    def fixture_interaction_write(event_id:str,text:str)->str:
        assert text==KINDS["official.exchange"] and "sample-hidden" not in text
        assert event_id==event_key("sdk-test","selected")
        calls.append("write")
        before=21+2*len(observed)
        new=event_id not in observed
        if new:observed[event_id]=time.time()
        return json.dumps(dict(ok=True,event_id=event_id,written=new,duplicate=not new,
            revision=dict(before=before,after=21+2*len(observed)),interaction=dict(applied=new)))
    @service.tool()
    def test_only_stats()->str:
        return json.dumps([len(observed),calls])
    service.run(transport="stdio")


async def test():
    os.umask(0o077)
    checks=[]
    def ok(x,label):
        assert x,label
        checks.append(label)
    with tempfile.TemporaryDirectory(dir="/tmp",prefix="ds-") as work:
        area=Path(work).resolve()
        os.chmod(area,0o700)
        queue=area/"private.sqlite"
        params=StdioServerParameters(command=sys.executable,args=["-ISB",str(Path(__file__).resolve()),
                 sys.argv[1],"local-service"],cwd=area)
        v=Vault.create(area/"core",owner="sdk",scope="private")
        e=Engine(v,approved=(HEARTWAVE,))
        async with stdio_client(params) as (r,w):
            async with ClientSession(r,w) as peer:
                info=await peer.initialize()
                ok(info.serverInfo.name=="stand-in-only","isolated SDK server")
                active=True
                def access():return active
                bridge=MCPHeartwave(peer,granted=access)
                binding=Official(e,owner="sdk",session="sdk-test",installation="isolated",
                               queue=queue,call_tool=bridge,granted=access)
                binding.enable()
                def verifier(session,turn,kind):
                    return session=="sdk-test" and turn in ("selected","private","cancelled","revoked")
                def drive(link,kind,turn,**extra):
                    value=dict(hook_event_name=kind,session_id="sdk-test",turn_id=turn,
                               stop_hook_active=False,**extra)
                    result=subprocess.run([sys.executable,"-ISB",str(ROOT/"dieshi_host/work_hook.py"),
                           "--link",str(link)],cwd=area,input=json.dumps(value),capture_output=True,
                           timeout=7,text=True)
                    ok(result.returncode==0 and not result.stdout and "sample-hidden" not in result.stderr,
                       kind+" filtered")
                    return not result.stderr
                async def stats():
                    result=await peer.call_tool("test_only_stats",{})
                    return json.loads(result.content[0].text)
                begin,stop="UserPromptSubmit","Stop"
                with local_receiver(binding,area,verified_human_event=verifier) as link:
                    def events():
                        drive(link,begin,"private",prompt="不要写心潮 sample-hidden")
                        drive(link,stop,"private")
                        drive(link,begin,"cancelled",prompt="sample-hidden")
                        drive(link,"Interrupt","cancelled")
                        drive(link,stop,"cancelled")
                        drive(link,begin,"forged",prompt="sample-hidden")
                        drive(link,stop,"forged")
                    await asyncio.to_thread(events)
                    ok(await stats()==[0,[]],"no sends on opt out, interrupt, unverified turn")
                    await asyncio.to_thread(drive,link,begin,"selected",prompt="sample-hidden")
                    ok(await stats()==[0,[]],"prompt alone no sends")
                    ok(await asyncio.to_thread(drive,link,stop,"selected"),"completed stop acknowledged")
                    await asyncio.to_thread(drive,link,stop,"selected")
                    await asyncio.to_thread(drive,link,begin,"selected",prompt="sample-hidden")
                    await asyncio.to_thread(drive,link,stop,"selected")
                    active=False
                    await asyncio.to_thread(drive,link,begin,"revoked",prompt="sample-hidden")
                    await asyncio.to_thread(drive,link,stop,"revoked")
                    count,calls=await stats()
                    ok([count,calls]==[1,["snapshot","write","snapshot"]],"single simulated delivery")
                    receipt=binding._queue.get(event_key("sdk-test","selected"))
                    ok(receipt["phase"]=="verified" and receipt["post"]==receipt["observed"]==23,
                       "receipt corroborated")
                bridge.close()
                ok(not link.exists() and not link.with_suffix(".sock").exists(),"link removed")
                ok(b"sample-hidden" not in queue.read_bytes() and not v.history(),"no raw prompt or memory")
    print(json.dumps(dict(sdk=importlib.metadata.version("mcp"),protocol=info.protocolVersion,
          live=False,host="stand-in",production_writes=0,simulated=count,calls=calls,checks=checks),indent=2))


if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[2]=="local-service":
        simulated()
    else:
        asyncio.run(test())
