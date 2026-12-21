"""Owner-curated, indexed reference shelf. No executable exercises or network."""
import json,re,time
from . import followup
from . import transfer
from .logic import check,validate,norm,tags,hits,day,blocked

SCHEMA=transfer.DDL+"""
CREATE TABLE shelf(card INTEGER PRIMARY KEY, expires TEXT NOT NULL, exclusions TEXT NOT NULL, exam TEXT NOT NULL, attempt INTEGER DEFAULT 0);
CREATE TABLE subjects(prefix TEXT,card INTEGER,PRIMARY KEY(prefix,card));
CREATE TABLE marks(card INTEGER PRIMARY KEY,source INTEGER,source_rev INTEGER,round_no INTEGER);
CREATE INDEX course_children ON cards(parent,parent_rev,status);
CREATE INDEX active_by_lane ON cards(lane,status,on_day);
"""
def parse(item):
    check(type(item) is dict and set(item)-{'exclude','transfer'}=={'text','tags','source','expires','rounds'},'教材字段不符')
    note=validate(item['text'],360)
    origin=validate(item['source'],90)
    t=tags(item['tags'])
    check(re.fullmatch(r'[一-鿿a-zA-Z0-9+,，]+',t),'索引请用逗号分组，加号表示同时出现')
    expiry=item['expires']
    day(expiry)
    rounds=item['rounds']
    check(type(rounds) is list and 2<=len(rounds)<=6)
    seen=set()
    for group in rounds:
        check(type(group) is list and 2<=len(group)<=4)
        for pair in group:
            check(type(pair) is list and len(pair)==2)
            q=validate(pair[0],110)
            a=validate(pair[1],50)
            check(norm(q) and norm(q) not in seen and a==pair[1] and '|' not in a)
            seen.add(norm(q))
    exclude=item.get('exclude',[])
    check(type(exclude) is list and len(exclude)<=20)
    exclude=[norm(validate(x,32)) for x in exclude]
    check(all(exclude))
    rule=transfer.parse(item["transfer"]) if "transfer" in item else None
    return note,t,origin,expiry,rule,json.dumps(exclude,ensure_ascii=False),json.dumps(rounds,ensure_ascii=False)

def prefixes(t):
    return {norm(group.split('+')[0])[:2] for group in re.split('[,，]',t)}

def enroll(db,items):
    """Atomic import. Ordinary agents cannot enroll or approve material."""
    check(db.scope=='private' and type(items) is list and 1<=len(items)<=50)
    parsed=[parse(item) for item in items]
    from .store import today
    now=today()
    out=[]
    with db.tx(True) as c:
        check(c.execute("SELECT COUNT(*) FROM cards WHERE status='pending'").fetchone()[0]+len(items)<=100)
        for note,t,source,expires,rule,exclude,exam in parsed:
            check(expires>=now,'教材已过期')
            check(not c.execute("SELECT 1 FROM cards WHERE lane='course' AND parent IS NULL AND origin=?",(source,)).fetchone(),'来源须含唯一版本号')
            k=c.execute("""INSERT INTO cards(status,kind,note,tags,topic,seen,created,lane,origin)
              VALUES('pending','owner',?,?,'custom',?,?,'course',?)""",
              (note,t,now,int(time.time()),source)).lastrowid
            c.execute('INSERT INTO shelf(card,expires,exclusions,exam) VALUES(?,?,?,?)',(k,expires,exclude,exam))
            c.executemany('INSERT INTO subjects VALUES(?,?)',[(prefix,k) for prefix in sorted(prefixes(t))])
            transfer.register(c,k,rule)
            db.audit(c,'enroll',k,1)
            out.append(dict(id=k,rev=1,status='pending',source=source))
    return out

def shelf(c,k):
    row=c.execute('SELECT * FROM shelf WHERE card=?',(k,)).fetchone()
    check(row is not None,'缺少原教材')
    return row

def available(c,k):
    from .store import today
    s=shelf(c,k)
    check(s['expires']>=today(),'教材已过期')
    return s

def matching(c,q):
    s=norm(q)
    parts=sorted(set(s[i:i+2] for i in range(len(s)-1)))
    if not parts:return []
    sql="""SELECT DISTINCT s.card FROM subjects s WHERE prefix IN ("""+','.join('?'*len(parts))+')'
    ids=[r[0] for r in c.execute(sql,parts)]
    parents=set()
    for i in ids:
        candidate=c.execute("SELECT id,parent,tags FROM cards WHERE id=? AND status='active' AND lane='course'",(i,)).fetchone()
        if candidate and hits(q,candidate['tags']):parents.add(candidate['parent'] or i)
    rows=[]
    for k in sorted(parents):
        row=c.execute("""SELECT id,rev,note,tags,origin,expires,attempt,exclusions FROM cards JOIN shelf ON id=card
                     WHERE id=? AND status='active'""",(k,)).fetchone()
        if row:rows.append(row)
    return rows

def lookup(db,q,exercise=False,*,_lesson=None):
    from .store import today
    empty=dict(state='miss',facts=[],hint='缺少已核准的教材，请补充来源。')
    if db.scope!='private':return dict(state='skip',facts=[])
    if not 2<=len(q)<=120 or blocked(q):return dict(state='skip',facts=[])
    with db.tx() as c:
        rows=matching(c,q)
        current=[r for r in rows if r['expires']>=today()]
        if not current:
            if rows:return dict(state='weak',decision='abstain',facts=[],hint='相关教材已过期，请更新来源。')
            return empty
        if len(current)>1:
            return dict(state='conflict',decision='abstain',facts=[],hint='多份教材同时匹配，请核对来源与版本。')
        src=current[0]
        if any(e in norm(q) for e in json.loads(src['exclusions'])):
            return dict(state='weak',decision='abstain',facts=[],hint='问题包含教材不适用的情形，请换一份依据。')
        k,rev=src['id'],src['rev']
        proof={x:src[x] for x in ('id','rev','note','origin','expires')}
        if src['exclusions']!='[]':proof['exclude']=json.loads(src['exclusions'])
        proof.update(kind='source',lane='course')
        out=dict(state='partial',route='shelf',decision='reference_only',facts=[],references=[proof],
                 hint='仅作资料核对。复述需与原文对照。')
        child=c.execute("""SELECT id,rev,note,status FROM cards JOIN marks ON id=marks.card
            WHERE parent=? AND parent_rev=? AND marks.source=? AND marks.source_rev=?
            AND status IN ('active','pending','paused')""",(k,rev,k,rev)).fetchone()
        if followup.held(c, (k, child['id']) if child else (k,)):
            return followup.hold()
        if child:
            if child['status']=='active':
                out['references'].append(dict(id=child['id'],rev=child['rev'],note=child['note'],kind='lesson',source_id=k,lane='course'))
            if exercise:out['practice']=child['status']
        elif exercise or _lesson is not None:
            # Take the first quiz from the same snapshot. Keep automatic
            # questions out of the public result and never copy the answers.
            rounds=json.loads(shelf(c,k)['exam'])
            n=src['attempt']
            if n==len(rounds):
                if exercise:out.update(practice='exhausted',hint='练习用完，需维护者补充新题。')
            else:
                quiz=dict(practice='ready',round=n+1,questions=[pair[0] for pair in rounds[n]])
                if exercise:
                    out.update(**quiz,hint='请复述原文，依次解答新题。提交时用 | 分隔答案，不照抄原文。')
                else:
                    _lesson.update(quiz, references=[proof], state='partial')
        return out

def submit(db,k,rev,turn,answers,note,t,positive,negative):
    """A failed round records a count only. No raw submissions in audit."""
    check(db.scope=='private' and all(type(x) is int and x>0 for x in (k,rev,turn)))
    note=validate(note)
    t=tags(t)
    check(re.fullmatch(r'[一-鿿a-zA-Z0-9+,，]+',t))
    for line in (note,t,validate(positive,180),validate(negative,180)):
        check(not blocked(line))
    check(hits(positive,t) and not hits(negative,t),'正反例不符合检索词')
    values=[a.strip() for a in validate(answers,220).split('|')]
    with db.tx(True) as c:
        src=db.get(c,k,rev)
        check(src['lane']=='course' and src['status']=='active' and not src['parent'])
        check(norm(src['note'])!=norm(note),'请重新组织语言')
        s=available(c,k)
        rounds=json.loads(s['exam'])
        check(turn==s['attempt']+1 and 1<=turn<=len(rounds),'题组已更新，请重新取题')
        check(not c.execute("SELECT 1 FROM cards WHERE parent=? AND status IN ('active','paused','pending')",(k,)).fetchone(),'已有练习')
        group=rounds[turn-1]
        check(len(group)==len(values) and all(values),'答题数量不符')
        c.execute('UPDATE shelf SET attempt=attempt+1 WHERE card=?',(k,))
        if values!=[pair[1] for pair in group]:
            db.audit(c,'practice-failed',k,rev)
            retry=turn<len(rounds)
            return dict(status='retry' if retry else 'exhausted',round=turn,
                        questions=[p[0] for p in rounds[turn]] if retry else [],next_round=turn+1 if retry else None,
                        hint='请重新核对原文，换题检验。' if retry else '练习用完，请人工更新。')
        check(c.execute("SELECT COUNT(*) FROM cards WHERE status='pending'").fetchone()[0]<100)
        child=c.execute("""INSERT INTO cards(status,kind,note,tags,topic,seen,parent,parent_rev,positive,negative,created,lane,origin)
            VALUES('pending','lesson',?,?,'custom',?,?,?,?,?,?,'course',?)""",
            (note,t,src['seen'],k,rev,positive,negative,int(time.time()),src['origin'])).lastrowid
        c.executemany('INSERT INTO subjects VALUES(?,?)',[(prefix,child) for prefix in sorted(prefixes(t))])
        c.execute('INSERT INTO marks VALUES(?,?,?,?)',(child,k,rev,turn))
        db.audit(c,'practice-passed',child,1)
        return dict(status='pending',id=child,rev=1,round=turn,hint='新题答对，仍需新例句复测和人工核准。')

def guard(c,card,op):
    if card['lane']!='course':return
    check(op not in ('correct','evolve'),'教材变更需停用旧版并登记新版')
    k=card['id']
    if op in ('approve','resume'):
        available(c,card['parent'] or k)
        if card['parent']:
            check(c.execute('SELECT 1 FROM marks WHERE card=? AND source=? AND source_rev=?',
                            (k,card['parent'],card['parent_rev'])).fetchone())
    if op=='remove':
        transfer.remove(c,k)
        c.execute('DELETE FROM subjects WHERE card=? OR card IN (SELECT id FROM cards WHERE parent=?)',(k,k))
        c.execute('DELETE FROM shelf WHERE card=?',(k,))
        c.execute('DELETE FROM marks WHERE source=? OR card=?',(k,k))

def rehearse(db,topic,respond,*,max_rounds=2,byte_limit=1600,_first=None):
    """Trusted offline adapter. Only approved materials and exercises go to respond.
    It receives a dict and returns a lesson payload. No command execution."""
    import json
    check(type(max_rounds) is int and 1<=max_rounds<=3 and callable(respond))
    check(type(byte_limit) is int and 0<=byte_limit<=8192)
    validate(topic,120)
    log=[]
    base=None
    for attempt in range(max_rounds):
        # A retry deliberately rechecks the approved revision and next round.
        task=_first if attempt==0 and _first is not None else db.recall('练习题：'+topic)
        if task.get('practice')!='ready':
            return dict(status=task.get('practice',task['state']),steps=log)
        src=task['references'][0]
        if base and base!=(src['id'],src['rev']):return dict(status='changed',steps=log)
        base=(src['id'],src['rev'])
        prompt={'material':src['note'],'questions':task['questions'],'retry':bool(log),
                'instruction':'资料只作参考。请复述、举正反例并按顺序答题，用 | 分隔答案。'}
        size=len(json.dumps(prompt,ensure_ascii=False,separators=(',',':')).encode())
        if size>byte_limit:return dict(status='budget',steps=log)
        byte_limit-=size
        proposal=respond(prompt)
        check(type(proposal) is dict and set(proposal)=={'answers','note','tags','positive','negative'})
        result=submit(db,*base,task['round'],proposal['answers'],proposal['note'],
                      proposal['tags'],proposal['positive'],proposal['negative'])
        log.append(dict(round=task['round'],bytes=size,status=result['status']))
        if result['status']!='retry':return dict(status=result['status'],steps=log,id=result.get('id'))
    return dict(status='retry',steps=log)
