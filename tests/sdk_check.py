"""Optional external client check. Requires mcp 1.x on the test host only."""
import asyncio,sys,tempfile,json,os,subprocess
from pathlib import Path
from mcp import ClientSession,StdioServerParameters,stdio_client
import importlib.metadata

async def main():
    binary=Path(sys.argv[1] if len(sys.argv)>1 else 'trial.py').resolve()
    print('MCP Python SDK',importlib.metadata.version('mcp'))
    with tempfile.TemporaryDirectory() as d:
        base=[sys.executable,'-B',str(binary),'--root',d+'/测试 路径']
        def cli(*a):
            return json.loads(subprocess.check_output([*base,*a],cwd=d))
        cli('init','--fixture')
        for write in [False,True,False]:
            args=[*base,'mcp']+(['--candidates'] if write else [])
            async with stdio_client(StdioServerParameters(command=args[0],args=args[1:],cwd=d)) as (r,w):
                async with ClientSession(r,w) as c:
                    hello=await c.initialize()
                    await c.send_ping()
                    names=[t.name for t in (await c.list_tools()).tools]
                    print(hello.protocolVersion,names)
                    assert ('observe' in names)==write and 'approve' not in names
                    async def call(tool,**kw):
                        reply=await c.call_tool(tool,kw)
                        assert not reply.isError
                        return json.loads(reply.content[0].text)
                    assert (await call('status'))['scope']=='private'
                    assert (await call('recall',query='红线'))['state']=='hit'
                    assert (await c.call_tool('approve',{'id':2})).isError
                    assert (await c.call_tool('recall',{'query':'红线','owner':'other'})).isError
                    weak=await call('recall',query='破晓时在路上播放的那首叫什么？')
                    assert weak['state']=='weak' and not weak['facts'] and '雨巷' not in str(weak)
                    joined=await call('recall',query='串联：外套+端点')
                    assert joined['state']=='related' and len(joined['references'])==2 and not joined['facts']
                    trace=await call('recall',query='沿线找：松绿色外套')
                    assert trace['decision']=='reference_only' and trace['references'][0]['id']==2 and not trace['facts']
                    assert (await c.call_tool('separate',{})).isError
                    if write:
                        a=await call('observe',text='我喜欢乌龙茶')
                        assert not (await call('recall',query='乌龙茶'))['facts']
                        cli('approve',str(a['id']),'1')
                        assert (await call('recall',query='乌龙茶'))['facts']
                        assert (await call('propose',note='书签夹在第七页',tags='书签'))['status']=='pending'
                        ex=await call('paraphrase',id=a['id'],rev=2,positive='早餐配什么茶|早饭常喝的饮品',negative='早餐在哪吃')
                        assert ex['status']=='pending'
                        query='换句话找：早饭常喝的饮品呢'
                        assert not (await call('recall',query=query)).get('references')
                        cli('approve',str(ex['id']),'1')
                        assert (await call('recall',query=query))['references'][0]['id']==a['id']
                        l=await call('lesson',id=3,rev=2,note='画笔再落下时应对齐上次末尾',tags='对齐+抬笔',positive='抬笔如何对齐',negative='标题怎么对齐')
                        cli('approve',str(l['id']),'1')
                        assert '画笔' in str(await call('recall',query='抬笔对齐'))
                        entry=cli('enroll',str(Path(__file__).resolve().parents[1]/'dieshi_trial'/'examples.json'))[0]
                        key=entry['id']
                        cli('approve',str(key),'1')
                        t=await call('recall',query='练习题：红线跨屏')
                        assert t['round']==1,t
                        payload=dict(id=key,rev=2,note='坐标先加旧偏移再减新偏移',tags='接缝+坐标',positive='怎样接缝坐标一致',negative='纸张的尺寸怎么算')
                        f=await call('lesson',**payload,round=1,answers='32|795')
                        assert f['status']=='retry' and f['next_round']==2
                        res=await call('lesson',**payload,round=2,answers='36|0')
                        assert res['status']=='pending'
                        cli('assess',str(res['id']),'1','不同画布的接缝坐标','文本排版')
                        cli('approve',str(res['id']),'1')
                        assert len((await call('recall',query='查书架：接缝坐标'))['references'])==2
                        move='如何在沙盘上换原点后保留同一个点'
                        assert (await call('recall',query=move))['reason']=='missing'
                        assert (await call('recall',query=move+'，只有平移'))['decision']=='reference_only'
                        assert (await call('recall',query=move+'，需要旋转'))['reason']=='excluded'
                        print('PASS: SDK transfer, incomplete, applicable and excluded')
                        print('PASS: SDK course, retry, pending, owner approval, paired recall')
                    elif 'l' in locals():
                        assert '乌龙茶' in str(await call('recall',query='乌龙茶'))
                        assert (await call('recall',query=query))['references'][0]['id']==a['id']
                        cli('correct','3','2','试验新规则')
                        assert '画笔' not in str(await call('recall',query='抬笔对齐'))
                    else:
                        assert (await c.call_tool('observe',{'text':'我喜欢乌龙茶'})).isError
    print('PASS: SDK initialize, ping, discovery, tools, restart, correction, access boundaries')
asyncio.run(main())
