"""One-hop vocabulary suggestions for local review. Never called by recall."""
import re
from . import paired, situations as sc, tutor, adaptive, postings
from .logic import check, validate, norm, blocked, STRICT, WHEN
from .rehearsal import TrialView
from .store import today

# Related in some contexts, NOT interchangeable. No card numbers or answers.
LEXICON = tuple(g.split() for g in (
    '弹钢琴 练习钢琴 弹琴 练琴',
    '打拍子 打节奏 数拍子 数拍',
    '搭巴士 坐公交 乘公交 乘巴士 坐公共汽车',
    '坐哪 坐哪里 选座 挑座位 选座位 坐哪儿',
    '修图 处理照片 后期修片 修照片',
    '暗部 背光处 暗调 阴影',
    '衣夹 夹子 晾衣夹',
    '晾衫 晾衣服 晒外套 晒衣服',
    '做吐司 烤吐司 做方包 做面包',
    '发酵 醒发 膨起来',
    '骑行 骑车 骑单车 骑自行车',
    '头盔 安全帽 骑行盔',
    '拍鸟 拍野生飞禽 拍飞鸟 拍飞禽',
    '长焦 远摄镜 远摄镜头 长焦镜头',
    '扎营 露营 搭帐篷 野营',
    '提灯 灯具 营灯 露营灯',
    '养花 照顾绿植 养绿植 种花',
    '喷水 补水 浇花 浇水',
    '装订 做书 装帧 订书',
    '封面 外皮 书皮 封皮',
))

def vocabulary(groups):
    check(type(groups) is list and len(groups)<=16)
    return LEXICON+tuple(tutor.GROUPS)+tuple(sc.parse(x) for x in groups)

def links(q, groups):
    # Reverse index for this question only. Never take the transitive closure.
    out={}
    for family in vocabulary(groups):
        present={v for v in family if v in q and len(v)<=12}
        for old in family:
            out.setdefault(old,set()).update(present)
    # Merge overlapping families first, then keep the longest unique span
    # per original cue. Do not combine different cards or different sources.
    for old,present in out.items():
        out[old]={v for v in present if not any(
            v!=w and v in w and q.count(v)==q.count(w)==1 for w in present)}
    return out

def eligible(q):
    return (q.startswith('我') and not any((blocked(q),STRICT.search(q),
        sc.GUARD.search(norm(q)),adaptive.denied(q),adaptive.shifted(q),
        adaptive.intent(q),WHEN.search(q),sc.PAST.search(q),sc.NOW.search(q),
        sc.QUANTITY.search(q),re.search('[^一-鿿a-zA-Z？?。]|[？?。].',q))))

def by_example(rows,q):
    """Only complete a single rectangle within one card. No inferred edges."""
    graph={}
    for row in rows:
        a,b=row['a'],row['b']
        graph.setdefault(a,{})[b]=row['id']
        graph.setdefault(b,{})[a]=row['id']
    for u in graph:
        if u not in q:continue
        for v in graph:
            if u>=v or v not in q or v in graph[u]:continue
            if not sc.paired_match(q,u,v):continue
            for x in graph[u]:
                for y in graph[v]:
                    if y in graph[x]:
                        yield u,v,[graph[u][x],graph[x][y],graph[y][v]]

def candidate(view,c,q,ref,groups):
    if not eligible(q) or not tutor.empty(view.recall(q,ref)):return
    mapping=links(q,groups)
    keys=set()
    cues={k[:2] for k,v in mapping.items() if v}
    for clause,args in postings.batches(cues|set(postings.grams(q))):
        for r in c.execute('SELECT DISTINCT card FROM context_terms WHERE cue IN '+clause+' LIMIT 257',args):
            keys.add(r[0])
            if len(keys)>256:return
    found={}
    for clause,args in postings.batches(keys):
        pool={}
        for row in c.execute("""SELECT p.card,p.id,p.a,p.b,d.rev,d.note,x.avoid
                FROM paired p JOIN contexts x ON x.card=p.card JOIN cards d ON d.id=p.card
                WHERE x.horizon='usual' AND d.status='active' AND d.lane='context'
                AND d.kind='owner' AND p.card IN """+clause+' ORDER BY p.id',args):
            if any(w in q for w in row['avoid'].split('|')):continue
            pool.setdefault(row['card'],[]).append(row)
        for key,rows in pool.items():
            def add(words,path,reason):
                token=(key,tuple(sorted(words)),tuple(path))
                if token in found:return
                evidence=[[r['a'],r['b']] for i in path for r in rows if r['id']==i]
                found[token]=dict(id=key,rev=rows[0]['rev'],source_ids=path,
                    reason=reason,evidence=evidence,words=sorted(words),note=rows[0]['note'])
            for u,v,path in by_example(rows,q):
                add([u,v],path,'同卡三组已确认的说法')
            for row in rows:
                a,b=row['a'],row['b']
                for u in sorted(mapping.get(a,(a,) if a in q else ())):
                    for v in sorted(mapping.get(b,(b,) if b in q else ())):
                        if u==v or {a,b}=={u,v} or not sc.paired_match(q,u,v):continue
                        add([u,v],[row['id']],'本地近义词表')
            if len(found)>1:return
    if found:return next(iter(found.values()))

def suggest(db,q,groups=None):
    if db.scope!='private' or db.encoder is not None:return
    q=validate(q,96).lower()
    with db.tx() as c:
        return candidate(TrialView(db,c),c,q,today(),[] if groups is None else groups)

def review(db,q,draft,good,bad,apply=False,groups=None):
    """Retest the original miss, a paraphrase and a two-cue decoy atomically."""
    check(db.scope=='private' and db.encoder is None and type(apply) is bool)
    questions=[validate(s,96).lower() for s in (q,good,bad)]
    q,good,bad=questions
    check(type(draft) is dict and len(set(map(norm,questions)))==3 and eligible(good),
          '需要不同的本人问句，复测请用惯例')
    ref=today()
    with db.tx(True) as c:
        view=TrialView(db,c)
        current=candidate(view,c,q,ref,[] if groups is None else groups)
        check(current and current==draft,'候选已变化，请重新试问')
        key,rev=current['id'],current['rev']
        a,b=current['words']
        check(not blocked(bad) and not sc.GUARD.search(norm(bad)),
              '这句会被预先过滤，无法检验词对。请用具体角色或物品，如「我在店里看编辑怎么改稿？」')
        check(sc.paired_match(good,a,b) and bad.count(a)==bad.count(b)==1
              and not STRICT.search(bad)
              and not WHEN.search(bad) and not sc.PAST.search(bad) and
              not sc.QUANTITY.search(bad),'复测与干扰句均需含两段词，干扰句请换对象')
        row=paired.source(db,c,key,rev)
        check(c.execute('SELECT count(*) FROM paired WHERE card=?',(key,)).fetchone()[0]<12,
              '一张卡最多十二对')
        def ask():return [view.recall(s,ref) for s in questions]
        before=ask()
        check(all(map(tutor.empty,before)),'请用原本都无命中的问句')
        c.execute('SAVEPOINT nearby')
        pid=c.execute('INSERT INTO paired(card,a,b) VALUES(?,?,?)',(key,a,b)).lastrowid
        new=paired.bump(view,c,row,'confirm-nearby-%d-from-%s'%(pid,','.join(map(str,current['source_ids']))))
        after=ask()
        passed=after[2]==before[2] and all(
            r.get('decision')=='reference_only' and not r['facts'] and
            [(x['id'],x['rev'],x.get('pair_id')) for x in r.get('references',[])]
            ==[(key,new,pid)] for r in after[:2])
        applied=apply and passed
        if not applied:c.execute('ROLLBACK TO nearby')
        c.execute('RELEASE nearby')
        return dict(id=key,words=[a,b],passed=passed,applied=applied,
                    rev=new if applied else rev,pair_id=pid if applied else None,
                    states=[r['state'] for r in after])

def demo():
    from tempfile import TemporaryDirectory
    from pathlib import Path
    from .store import initialize
    with TemporaryDirectory() as td:
        db=initialize(Path(td)/'demo')
        k=db.add('写东西时，我会先把背景音乐关掉。','手记',kind='owner')['id']
        sc.bind(db,k,1,'usual','创作','配乐','直播')
        db.manage('approve',k,2)
        for i,(a,b) in enumerate([('店里','写稿'),('书房','写稿'),('书房','改稿')]):
            lines=[f'我在{a}怎么{b}？',f'我平时{a}会{b}吗？',f'我在{a}用什么工具？',
                   f'我在外面怎么{b}？',f'我在{a}通常怎么{b}？']
            check(paired.exercise(db,k,3+i,lines,sorted([a,b]))['applied'])
        q='我在店里改稿呢？'
        good='我平常在店里怎么改稿？'
        bad='我在店里看编辑怎么改稿？'
        qs=[q,'我在店里通常怎么改稿？',bad,'我上次在店里改稿呢？','我在书房改稿呢？']
        def take():return [db.recall(s) for s in qs]
        stages=[take()]
        x=suggest(db,q)
        trial=review(db,q,x,good,bad)
        check(trial['passed'])
        stages.append(take())
        saved=review(db,q,x,good,bad,True)
        check(saved['applied'])
        stages.append(take())
        paired.withdraw(db,k,saved['rev'],saved['pair_id'])
        stages.append(take())
        return dict(stages=stages,questions=qs,draft=x,trial=trial,good=good)
