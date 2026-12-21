"""Disposable workstation acceptance run. Never accepts a data directory."""
import argparse
import json
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dieshi_trial import MemoryPort, Store
from dieshi_trial.activity import ActivityPort
from dieshi_trial.handoff import JournalSlot
from dieshi_trial.journal import Journal
from dieshi_trial.logic import check
from dieshi_trial.pocket import dispatch
from dieshi_trial.runtime import Runtime
from dieshi_trial.setup import setup
from dieshi_trial.studio import seed_studio

FACT = '临时来电不方便，提前约好可以打电话，也可以发消息。'
ASK = '还记得来电条件吗？'
SPOKEN = '我想自己拿主意，又想有人陪，你觉得我怎么想的？'


def readonly_mcp(config):
    req = [dict(id=1,method='initialize',params=dict(protocolVersion='2025-11-25',
           capabilities={},clientInfo=dict(name='device-check',version='1'))),
           dict(method='notifications/initialized'),dict(id=2,method='tools/list')]
    for name,args in [('recall',dict(query='来电条件')),('recall',dict(query='别查来电条件')),
                      ('retract_interpretation',{}),('propose',dict(note='测试',tags='试验'))]:
        req.append(dict(id=len(req),method='tools/call',params=dict(name=name,arguments=args)))
    stream=''.join(json.dumps(dict(jsonrpc='2.0',**r))+'\n' for r in req)
    process=subprocess.run([config['command'], *config['args']],input=stream,
        timeout=15,capture_output=True,text=True,check=True)
    rows=[json.loads(line) for line in process.stdout.splitlines()]
    check([r['id'] for r in rows]==list(range(1,7)))
    init, listing, hit, deny, revoke, write=[r['result'] for r in rows]
    names=sorted(t['name'] for t in listing['tools'])
    check(names==['recall','status'] and revoke['isError'] and write['isError'])
    check(not hit['isError'] and not deny['isError'])
    facts=json.loads(hit['content'][0]['text'])['facts']
    check([r['note'] for r in facts]==[FACT])
    check(json.loads(deny['content'][0]['text'])['state']=='skip')
    return dict(tools=names,protocol=init['protocolVersion'],fact=FACT,refusal='skip',
                write_rejected=True,retract_rejected=True)


def populate(db):
    seed_studio(db)
    k=db.add(FACT,'来电条件')['id']
    db.manage('approve',k,1)
    activity=ActivityPort(db,'writer',quiet=(0,0))
    activity.plan('call','contact',action='visit')
    check(activity.attempt('call',permitted=True)=='reserved')
    activity.outcome('call','confirmed',receipt='fixture-call')
    activity.reflect('call','她的反问表示她在生气。',model='sample',source='self',stage='tentative')
    j=Journal(activity,enabled=True)
    j.record('contact','我猜她在生气。',model='sample',source='self',
             stage='tentative',evidence=[('call',1)])
    j.share('contact',1,allow=True)
    return j


def turn(host,q,event,**options):
    return host.request([dict(role='user',content=q)],event=event,
                        **host.port.binding,**options)['block']


def inspect_after(db,window):
    journal=Journal(ActivityPort(db,'writer'),enabled=True)
    host=Runtime(MemoryPort(db,window,'device',personal_review=True))
    check(not journal.handoff('contact')['block'] and not journal.port.views('call'))
    check(not dispatch(db,dict(op='journal'))['items'])
    check(FACT in turn(host,ASK,'fact'))
    check(not turn(host,'我问进度就是催你吗？','question'))
    check(not turn(host,'我现在真的急，先给结论','urgent'))
    return dict(journal='clear',source='withdrawn',shared=0,fact=FACT,
                question='clear',urgent='clear')


def exercise(approve, report):
    with tempfile.TemporaryDirectory(prefix='dieshi-device-') as tmp:
        root=Path(tmp).resolve()/'demo'
        config=setup(root)['mcpServers']['dieshi']
        db=Store(root)
        j=populate(db)
        host=Runtime(MemoryPort(db,'first','device',personal_review=True))
        before=db.cards()
        report['mcp_before']=readonly_mcp(config)
        block=turn(host,SPOKEN,'review')
        refs=json.loads(block.split('\n',1)[1])['references']
        check(sorted((r['id'],r['rev']) for r in refs)==[(k,2) for k in range(1,5)])
        check(not turn(host,'之前有人问我怎么看亲密和独处？','quoted'))
        check(not turn(host,'别查，'+SPOKEN,'denied'))
        check(not turn(host,SPOKEN,'conflict',other='conflict'))
        check(not turn(host,SPOKEN,'review'))
        report['review']=dict(cards=4,quoted='clear',denied='clear',conflict='clear',replay='clear')
        slot=JournalSlot(j)
        queued=slot.prepare('contact',permitted=True)
        other=JournalSlot(Journal(ActivityPort(Store(root),'writer'),enabled=True))
        pending=other.prepare('contact',permitted=True)
        check(queued and pending)
        check(not turn(host,'我只是问问','clarify'))
        snap=j.snapshot('contact')
        note=snap['view']
        cited=snap['confirmed_actions'][0]
        check('生气' in note['note'] and len(dispatch(db,dict(op='journal'))['items'])==1)
        if approve(note,cited) is not True:
            check(j.snapshot('contact')==snap and db.cards()==before)
            report['correction']='cancelled'
            return
        result=slot.retract('contact',event=cited['event'],view_rev=cited['view']['rev'],
                            journal_rev=note['rev'],confirm=True)
        check(result['action']=='clear' and not result['block'])
        check(not slot.take(queued,permitted=True)['block'])
        check(not other.take(pending,permitted=True)['block'])
        check(not j.handoff('contact')['block'] and FACT in turn(host,ASK,'fact-after'))
        report['correction']=dict(queued_cleared=2,same_window='clear',rev=result['journal_rev'])
        report['reopen']=inspect_after(Store(root),'second')
        report['mcp_after']=readonly_mcp(config)
        check(db.cards()==before and report['mcp_before']==report['mcp_after'])
        check([r['stage'] for r in j.history('contact')]==['withdrawn','tentative'])
        report['history_preserved']=True


def confirm(note,cited):
    print('\n临时库 · 仅限这次虚构练习\n保留事实  '+FACT)
    print(f"手记 v{note['rev']}  {note['note']}")
    print(f"依据 v{cited['view']['rev']}  {cited['view']['note']}")
    print('“我只是问问”没有自动改库。确认后撤回这条看法和整篇手记，保留审阅历史。')
    return input('输入 1 确认模拟撤回，直接回车取消  ').strip()=='1'


def http_checks():
    import unittest
    import io
    tests=['tests.test_rc6.Scenarios.test_owner_only','tests.test_rc36.Pocket.test_loopback']
    suite=unittest.defaultTestLoader.loadTestsFromNames(tests)
    result=unittest.TextTestRunner(stream=io.StringIO()).run(suite)
    blocked=[t.id() for t,err in result.errors if 'PermissionError' in err and 'server_bind' in err]
    if result.wasSuccessful() and not result.skipped and result.testsRun==2:
        return 'passed'
    if set(blocked)==set(tests) and not result.failures:
        return 'blocked'
    return 'failed'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--simulate',action='store_true',help='仅在一次性虚构库里模拟确认')
    args=parser.parse_args()
    os.umask(0o077)
    result=dict(mode='synthetic' if args.simulate else 'interactive_fixture',
                os=platform.system(),machine=platform.machine(),python=platform.python_version(),
                sqlite=sqlite3.sqlite_version,model_calls=0)
    if not args.simulate:
        print('叠时  /  Mac 验收练习\n只用临时虚构数据。无需密钥，不接现役库。')
    exercise((lambda *_: True) if args.simulate else confirm,result)
    result['temporary_store']='removed'
    if result['correction']=='cancelled':
        print('已取消，虚构库已清理。')
        return 2
    result['http']=http_checks()
    if args.simulate:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    else:
        print('\n✓ 口语回顾取回四卡，转述、拒查、冲突及重复请求留空。')
        print('✓ 旧窗口和第二窗口的待发手记已失效，重开库仍保留来电条件。')
        print('✓ 两次独立 MCP 进程仅开放 status 和 recall，写入与撤回请求均被拒绝。')
        print('✓ 临时库已清理。')
        print('本机 HTTP 两项  '+dict(blocked='端口受限，未通过',failed='失败',passed='通过')[result['http']])
        print('尚未调用真实模型或连接手机。')
    return 0 if result['http']=='passed' else 3


if __name__=='__main__':
    sys.exit(main())
