#!/usr/bin/env python3
"""Offline trial runner. Run without arguments for disposable MCP smoke test."""
import argparse,sys,os,json,tempfile,subprocess,sqlite3
from pathlib import Path
from dieshi_trial.store import Store,initialize,check
from dieshi_trial.version import RELEASE
from dieshi_trial.fixture import seed
from dieshi_trial.rpc import serve

HERE=Path(__file__).resolve().parent
def cmd(root,write=False):
    return [sys.executable,'-B',str(HERE if HERE.is_file() else HERE/'trial.py'),'--root',str(Path(root).absolute()),'mcp']+(['--candidates'] if write else [])

def smoke():
    print('叠时',RELEASE,'· 离线试用  /  Python',sys.version.split()[0],'SQLite',sqlite3.sqlite_version,flush=True)
    with tempfile.TemporaryDirectory(prefix='dieshi-') as tmp:
        folder=Path(tmp)/'trial'
        db=initialize(folder)
        seed(db)
        def run(calls):
            rows=[dict(method='initialize',params={'protocolVersion':'2025-11-25','capabilities':{},'clientInfo':{'name':'tester','version':'1'}},id=1),
                  dict(method='notifications/initialized'),dict(method='tools/list',id=2)]
            for i,(name,args) in enumerate(calls):
                rows.append(dict(method='tools/call',params=dict(name=name,arguments=args),id=i+3))
            stream=''.join(json.dumps(dict(jsonrpc='2.0',**r))+'\n' for r in rows)
            r=subprocess.run(cmd(folder,True),input=stream,text=True,capture_output=True,timeout=12,check=True)
            data=[json.loads(line)['result'] for line in r.stdout.splitlines()]
            check(len(data)==len(calls)+2 and len(data[1]['tools'])==6 and not any(x['isError'] for x in data[2:]),'MCP 响应不符')
            return [json.loads(x['content'][0]['text']) for x in data[2:]]
        q=('recall',dict(query='风铃编号'))
        song,take,reset,line,cand,miss=run([
            ('recall',dict(query='天没亮我放给你听的曲子叫什么？')),
            ('recall',dict(query='明天出门去拿快递')),
            ('recall',dict(query='昨天额度从至少68%回到100%了？',ref='2030-04-03')),
            ('recall',dict(query='红线')),
            ('propose',dict(note='风铃编号为七号。',tags='风铃编号')),q])
        check(song['state']=='weak' and not song['facts'] and '雨巷' not in str(song) and take['state']=='miss','召回失败')
        check(reset['facts'] and '≤ 32' in reset['calculation'] and len(line['facts'])==2,'时间或关联失败')
        check(cand['status']=='pending' and not miss['facts'],'候选越界')
        print('01  缺证不报歌名 ✓   取快递未触发穿搭 ✓')
        print('02  例外日期',reset['event_day'],' · ',reset['calculation'],'✓   关联召回 ✓')
        db.manage('approve',cand['id'],cand['rev'])
        check('七号' in str(run([q])[0]),'重新启动未生效')
        db.manage('correct',cand['id'],2,'风铃编号为九号。')
        corrected=run([q])[0]
        check('九号' in str(corrected) and '七号' not in str(corrected),'更正失败')
        db.manage('pause',cand['id'],3)
        check(not run([q])[0]['facts'],'暂停失败')
        print('03  提案未生效 → 临时库模拟审批 → 重启后有效 → 更正 → 暂停 ✓')
        print('PASS  stdio loopback only / no Hermes runtime or LLM result')
    print('临时试用库已清理。')

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',help='dedicated pilot directory')
    sub=p.add_subparsers(dest='action')
    sub.add_parser('smoke')
    sub.add_parser('replay')
    sub.add_parser('studio')
    sub.add_parser('practice')
    sub.add_parser('journey')
    continuity=sub.add_parser('continuity')
    protocol=continuity.add_mutually_exclusive_group()
    protocol.add_argument('--legacy',action='store_true')
    protocol.add_argument('--journal',action='store_true')
    continuity.add_argument('--score',action='store_true')
    sub.add_parser('bench').add_argument('--holdout',action='store_true')
    sub.add_parser('desk')
    sub.add_parser('pocket')
    research=sub.add_parser('experiment')
    research.add_argument('--seed',type=int,default=37)
    research.add_argument('--rounds',type=int,default=3)
    mode=research.add_mutually_exclusive_group()
    mode.add_argument('--simulate',action='store_true')
    mode.add_argument('--score',action='store_true')
    m=sub.add_parser('read-text')
    m.add_argument('file');m.add_argument('source')
    sub.add_parser('scale').add_argument('--cards',type=int,choices=(1000,10000),default=10000)
    sub.add_parser('enroll').add_argument('file')
    sub.add_parser('classroom')
    sub.add_parser('transfer')
    sub.add_parser('metrics')
    m=sub.add_parser('usage')
    m.add_argument('receipt')
    for key in ('inputs','outputs'):m.add_argument(key,type=int)
    m.add_argument('--cached',type=int)
    sub.add_parser('revisions').add_argument('id',type=int)
    m=sub.add_parser('anchor')
    m.add_argument('note');m.add_argument('tags')
    m.add_argument('--who',default='unknown');m.add_argument('--lane',default='daily')
    m.add_argument('--origin',required=True)
    m.add_argument('--on-day',default='')
    sub.add_parser('try-phrase').add_argument('text')
    sub.add_parser('field')
    sub.add_parser('hunt').add_argument('text')
    start=sub.add_parser('init')
    start.add_argument('--scope',choices=['private','work'],default='private')
    start.add_argument('--fixture',action='store_true')
    for op in ('mcp','config'):
        sub.add_parser(op).add_argument('--candidates',action='store_true')
    for op in ('list','status','audit','review','inbox','review-batch'):sub.add_parser(op)
    sub.add_parser('pending-links').add_argument('--summary',action='store_true')
    for op in ('observe','recall'):
        a=sub.add_parser(op)
        a.add_argument('text');a.add_argument('--ref')
    for name in ('suggest-near','try-near','accept-near'):
        m=sub.add_parser(name)
        m.add_argument('question')
        m.add_argument('--group',action='append',default=[])
        if name!='suggest-near':
            m.add_argument('draft',type=json.loads)
            m.add_argument('good')
            m.add_argument('bad')
    sub.add_parser('near-demo')
    sub.add_parser('pair-demo')
    for name in ('try-pair','accept-pair','withdraw-pair'):
        m=sub.add_parser(name)
        m.add_argument('id',type=int)
        m.add_argument('rev',type=int)
        if name=='withdraw-pair':
            m.add_argument('pair_id',type=int)
        else:
            m.add_argument('lines',nargs=5)
            if name=='accept-pair':m.add_argument('--words',nargs=2,required=True)
    sub.add_parser('gap-demo')
    m=sub.add_parser('suggest-words')
    m.add_argument('question')
    for name in ('try-words','accept-words'):
        m=sub.add_parser(name)
        m.add_argument('draft',type=json.loads)
        for field in ('question','good','bad'):m.add_argument(field)
    sub.add_parser('context-demo')
    sub.add_parser('upgrade-copy').add_argument('destination')
    m=sub.add_parser('scope-card')
    m.add_argument('id',type=int);m.add_argument('rev',type=int)
    m.add_argument('horizon',choices=['once','usual'])
    for name in ('scene','focus','avoid'):m.add_argument(name)
    m.add_argument('--happened',default='')
    sub.add_parser('pieces-demo')
    sub.add_parser('repair-demo')
    a=sub.add_parser('rehearse')
    a.add_argument('id',type=int);a.add_argument('rev',type=int)
    a.add_argument('good');a.add_argument('bad');a.add_argument('--approve-if-passed',action='store_true')
    for op in ('assess','evolve','paraphrase','approve','remove','pause','resume','correct','teach','veto','link','keep-link','drop-link','separate','restore-trail'):
        a=sub.add_parser(op)
        a.add_argument('id',type=int);a.add_argument('rev',type=int)
        if op in ('paraphrase','assess'):
            a.add_argument('positive');a.add_argument('negative')
        if op in ('correct','evolve'):
            a.add_argument('note');a.add_argument('--tags')
        if op in ('teach','veto'):a.add_argument('phrase')
        if op in ('link','keep-link','drop-link','separate','restore-trail'):
            a.add_argument('dest',type=int);a.add_argument('dest_rev',type=int)
    a=sub.add_parser('ask')
    a.add_argument('text');a.add_argument('--ref')
    sub.add_parser('quiz').add_argument('arm',choices=('off','literal','on'))
    sub.add_parser('grade').add_argument('answers')
    args=p.parse_args()
    op=args.action
    if op in (None,'smoke'):return smoke()
    if op=='near-demo':
        from dieshi_trial.nearby import demo
        check(not args.root)
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='pair-demo':
        from dieshi_trial.paired import demo
        check(not args.root)
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='gap-demo':
        from dieshi_trial.tutor import demo
        check(not args.root)
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='context-demo':
        from dieshi_trial.context_demo import demo
        check(not args.root,'复演仅用临时库')
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='pieces-demo':
        from dieshi_trial.scenes import demo
        check(not args.root,'复演仅用临时库')
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='repair-demo':
        from dieshi_trial.rehearsal import demo
        check(not args.root,'复演仅用临时库')
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='scale':
        from dieshi_trial.scale import measure
        check(not args.root,'复演仅用临时库')
        data=measure(args.cards)
        del data['packets']
        print(json.dumps(data,ensure_ascii=False,indent=2))
        return
    if op=='transfer':
        from dieshi_trial.crosswalk import run
        check(not args.root,'复演仅用临时库')
        print(json.dumps(run(),ensure_ascii=False,indent=2))
        return
    if op=='classroom':
        from dieshi_trial.classroom import demo
        check(not args.root,'复演仅用临时库')
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='journey':
        from dieshi_trial.journal import demo
        check(not args.root,'复演仅用临时库')
        print(json.dumps(demo(),ensure_ascii=False,indent=2))
        return
    if op=='experiment':
        from dieshi_trial.experiment import experiment,parse
        check(not args.root,'实验仅用临时库')
        answers=parse(sys.stdin.buffer.read(262145)) if args.score else None
        report=experiment(answers,seed=args.seed,rounds=args.rounds,simulate=args.simulate)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return
    if op=='continuity':
        from dieshi_trial.continuity import exercise, challenge
        check(not args.root,'复演仅用临时库')
        data=None
        if args.score:
            raw=sys.stdin.buffer.read(16385)
            check(len(raw)<=16384)
            data=json.loads(raw)
            check(type(data) is dict)
        report=exercise(data) if args.legacy else challenge(data,journal=args.journal)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return
    if op=='bench':
        from dieshi_trial.bench import bench
        check(not args.root,'复演仅用临时库')
        if args.holdout:
            from dieshi_trial.bench import holdout
            raw=sys.stdin.buffer.read(262145)
            check(len(raw)<=262144,'评测输入过大')
            result=holdout(json.loads(raw))
        else:
            result=bench()
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    if op in ('practice','try-phrase'):
        from dieshi_trial.practice import report,try_phrase
        check(not args.root,'复演仅用临时库')
        data=report() if op=='practice' else try_phrase(args.text)
        print(json.dumps(data,ensure_ascii=False,indent=2))
        return
    if op=='hunt':
        from dieshi_trial.field import seed_field
        check(not args.root,'复演仅用临时库')
        with tempfile.TemporaryDirectory() as tmp:
            db=initialize(Path(tmp)/'trial')
            seed_field(db)
            print(json.dumps(db.recall(args.text,ref='2030-04-03'),ensure_ascii=False,indent=2))
        return
    if op=='field':
        from dieshi_trial.field import evaluate
        check(not args.root,'复演仅用临时库')
        print(json.dumps(evaluate(),ensure_ascii=False))
        return
    if op=='studio':
        from dieshi_trial.studio import studio
        check(not args.root,'复演仅用临时库')
        print(json.dumps(studio(),ensure_ascii=False,indent=2))
        return
    if op=='replay':
        from dieshi_trial.play import replay
        check(not args.root,'复演仅用临时库')
        print(json.dumps(replay(),ensure_ascii=False,indent=2))
        return
    if op in ('quiz','ask','grade'):
        from dieshi_trial.play import run
        check(not args.root,'临时演练无需指定目录')
        print(json.dumps(run(op,**{k:v for k,v in vars(args).items() if k not in ('action','root')}),ensure_ascii=False))
        return
    if not args.root:p.error('--root is required')
    if op=='upgrade-copy':
        from dieshi_trial.upgrade import upgrade
        result=upgrade(args.root,args.destination)
    elif op=='init':
        db=initialize(args.root,args.scope)
        if args.fixture:seed(db)
        result=db.status()
    else:
        db=Store(args.root)
        if op=='mcp':return serve(db,args.candidates)
        if op=='config':
            launch=cmd(args.root,args.candidates)
            print('mcp_servers:\n  dieshi_trial:\n    command: '+json.dumps(launch[0],ensure_ascii=False)+'\n    args: '+json.dumps(launch[1:],ensure_ascii=False))
            return
        from dieshi_trial.budget import totals,usage
        if op in ('desk','pocket'):
            from dieshi_trial.desk import serve_local
            return serve_local(db,pocket=op=='pocket')
        if op=='status':result=db.status()
        elif op in ('try-pair','accept-pair'):
            from dieshi_trial.paired import exercise
            result=exercise(db,args.id,args.rev,args.lines,getattr(args,'words',None))
        elif op=='withdraw-pair':
            from dieshi_trial.paired import withdraw
            result=withdraw(db,args.id,args.rev,args.pair_id)
        elif op in ('suggest-near','try-near','accept-near'):
            from dieshi_trial import nearby
            if op=='suggest-near':result=nearby.suggest(db,args.question,args.group)
            else:result=nearby.review(db,args.question,args.draft,args.good,args.bad,op=='accept-near',args.group)
        elif op=='suggest-words':
            from dieshi_trial.tutor import suggest
            result=suggest(db,args.question)
        elif op in ('try-words','accept-words'):
            from dieshi_trial.tutor import examine
            result=examine(db,args.draft,args.question,args.good,args.bad,op=='accept-words')
        elif op=='scope-card':
            from dieshi_trial.situations import bind
            result=bind(db,args.id,args.rev,args.horizon,args.scene,args.focus,args.avoid,args.happened)
        elif op=='read-text':
            from dieshi_trial.reading import ingest
            path=Path(args.file)
            check(db.scope=='private' and path.suffix.lower()=='.txt' and path.is_file() and not path.is_symlink() and path.stat().st_size<=30000)
            result=ingest(db,path.read_text(encoding='utf-8-sig'),args.source)
        elif op=='enroll':
            from dieshi_trial.courses import enroll
            path=Path(args.file)
            check(path.is_file() and not path.is_symlink() and path.stat().st_size<=512000)
            result=enroll(db,json.loads(path.read_text(encoding='utf-8')))
        elif op=='metrics':result=totals(db)
        elif op=='usage':result=usage(db,args.receipt,args.inputs,args.outputs,args.cached)
        elif op=='revisions':result=db.revisions(args.id)
        elif op=='rehearse':
            from dieshi_trial.rehearsal import test
            result=test(db,args.id,args.rev,args.good,args.bad,args.approve_if_passed)
        elif op=='assess':result=db.assess(args.id,args.rev,args.positive,args.negative)
        elif op=='anchor':result=db.add(args.note,args.tags,kind='owner',lane=args.lane,who=args.who,origin=args.origin,on_day=args.on_day)
        elif op=='list':result=db.cards()
        elif op=='audit':result=db.history()
        elif op in ('inbox','review-batch'):
            from dieshi_trial.inbox import queue, interactive
            result=queue(db) if op=='inbox' else interactive(db)
        elif op=='review':
            for c in db.cards():
                if c['status']!='pending':continue
                print(json.dumps(c,ensure_ascii=False,indent=2))
                choice=input('仅试验库  [y]确认  [n]移除  [回车]跳过  [q]退出 > ').strip()
                if choice=='q':break
                if choice in ('y','n'):db.manage('approve' if choice=='y' else 'remove',c['id'],c['rev'])
            result=db.status()
        elif op=='observe':result=db.observe(args.text,args.ref)
        elif op=='recall':result=db.recall(args.text,args.ref)
        elif op=='paraphrase':result=db.paraphrase(args.id,args.rev,args.positive,args.negative)
        elif op in ('correct','evolve'):result=db.manage(op,args.id,args.rev,args.note,args.tags)
        elif op in ('teach','veto'):
            db.teach(args.id,args.rev,args.phrase,op=='teach')
            result={'action':op}
        elif op in ('separate','restore-trail'):
            result=db.separate(args.id,args.rev,args.dest,args.dest_rev,op=='restore-trail')
        elif op=='pending-links':
            from dieshi_trial.followup import review_queue
            review=review_queue(db)
            result=review if args.summary else review['ready']
            if review['paused']:
                print(f"{review['paused']} 条关联涉及已暂停的卡片，恢复后可复核。",file=sys.stderr)
        elif op in ('keep-link','drop-link'):
            from dieshi_trial.followup import resolve
            result=resolve(db,args.id,args.rev,args.dest,args.dest_rev,op=='keep-link')
        elif op=='link':
            db.link(args.id,args.rev,args.dest,args.dest_rev)
            result={'action':op}
        else:result=db.manage(op,args.id,args.rev)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:main()
    except (ValueError,TypeError,OSError,sqlite3.Error,subprocess.SubprocessError) as exc:
        sys.exit('STOP: '+str(exc))
