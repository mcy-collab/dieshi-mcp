"""Private, explicitly scoped cards. No inference of habits from frequency."""
import re
from .logic import check, day, validate, norm, WHEN, STRICT, blocked, NUMBER
from . import adaptive,postings

DDL="""
CREATE TABLE contexts(card INTEGER PRIMARY KEY, horizon TEXT NOT NULL, happened TEXT NOT NULL,
    scene TEXT NOT NULL, focus TEXT NOT NULL, avoid TEXT NOT NULL);
CREATE TABLE context_terms(cue TEXT,card INTEGER,axis INTEGER,PRIMARY KEY(cue,card,axis)) WITHOUT ROWID;
CREATE INDEX by_context ON context_terms(card);
"""
PAIRS="""
CREATE TABLE paired(id INTEGER PRIMARY KEY AUTOINCREMENT, card INTEGER NOT NULL,
    a TEXT NOT NULL, b TEXT NOT NULL, UNIQUE(card,a,b));
"""
HABIT=re.compile('总是|都是|一直|习惯|一般|每次|平时|通常|以后|一贯|常常|向来|长期|平常|经常|都要|是不是都')
PAST=re.compile('上次|那次|那回|当时|那天|之前|当初|以前|上回|曾经')
NOW=re.compile('这次|这回|现在|此刻|眼下|今天|马上|这会|当下|本次|如今|刚刚|刚才')
RECALL=re.compile('记得|回忆|回顾|记着|记不记得')
GUARD=re.compile('不|别|勿|没|未必|拒绝|改了|改成|改为|变了|换成|相反|猜|替我|帮我|请你|转发|授权|帮忙|听说|他|她|客户|亲戚|邻居|家里人|同事|同学|同伴|要是|如果|假如|假设|也许|倘若|要不要|可能|或许|究竟谁|谁的|举例|故事|台词|转述|还是|或是|或者|前提|例外|弟弟|姐姐|儿子|女儿|我们家|爸|妈|同桌|对象|闺蜜|朋友|老公说|老婆说|据说')
QUANTITY=re.compile(r'几|多少|多长|多大|多远|多久|数量|次数|总数|合计|百分之|第[一二三四五六七八九十几0-9]|[0-9]+|'
                    r'[零〇一二两三四五六七八九十百千万]+(?:家|条|个|次|遍|回|页|段|份|件|种|人|位|张|天|年|月|点|时|分|秒|套|项|步|公里|块|元|成|本|句|号|周)')
def parse(s):
    words=[validate(w,24) for w in validate(s,180).split('|')]
    check(1<=len(words)<=8 and all(re.fullmatch('[一-鿿a-zA-Z0-9]{2,24}',w) for w in words),
          '每组一至八个词，单词需二至二十四个汉字或字母数字')
    words=[w.lower() for w in words]
    check(len(set(words))==len(words),'请合并重复词')
    return words

def bind(store,key,rev,horizon,scene,focus,avoid,happened=''):
    """Move a standalone anchor out of daily lookup until explicit reapproval."""
    check(store.scope=='private' and horizon in ('once','usual'))
    if horizon=='once':
        from .store import today
        check(day(happened)<=day(today()),'单次经历需要已发生的日期')
    else:check(happened=='','惯例卡不能附单次日期')
    groups=[parse(s) for s in (scene,focus,avoid)]
    flat=sum(groups,[])
    check(len(flat)==len(set(flat)),'三组词必须不同')
    with store.tx(True) as c:
        row=store.get(c,key,rev)
        check(row['status'] in ('pending','active','paused') and row['kind']=='owner'
              and row['lane'] in ('daily','context') and row['topic']=='custom'
              and not row['parent'] and not row['lenses'] and not row['on_day']
              and row['who'] in ('self','unknown'),'只适用于本人未限定日期和视角的独立生活原卡')
        check(not c.execute('SELECT 1 FROM paired WHERE card=?',(key,)).fetchone(),
              '请先撤回已有词对再改范围')
        prior=c.execute('SELECT horizon FROM contexts WHERE card=?',(key,)).fetchone()
        check(not prior or prior[0]==horizon,'请用另一张有独立依据的卡记录新范围')
        check(not c.execute("""SELECT 1 FROM cards WHERE parent=?
              UNION ALL SELECT 1 FROM aliases WHERE card=?
              UNION ALL SELECT 1 FROM links WHERE src=? OR dest=?
              UNION ALL SELECT 1 FROM separate WHERE a=? OR b=? LIMIT 1""",(key,)*6).fetchone(),
              '已有依附、别名或连线的卡请保留原状')
        check(row['status']=='pending' or c.execute("SELECT COUNT(*) FROM cards WHERE status='pending'").fetchone()[0]<100,'待核队列已满')
        c.execute('INSERT OR REPLACE INTO contexts VALUES(?,?,?,?,?,?)',(key,horizon,happened,*['|'.join(g) for g in groups]))
        c.execute('DELETE FROM context_terms WHERE card=?',(key,))
        c.execute("UPDATE cards SET lane='context',status='pending',rev=rev+1 WHERE id=?",(key,))
        store.audit(c,'scope-'+horizon,key,rev+1)
        return dict(id=key,rev=rev+1,status='pending',horizon=horizon)

def change(c,row,op):
    if row['lane']!='context':return
    key=row['id']
    check(op in ('approve','resume','pause','remove'),'请先停用有范围的卡，修改范围需重新核准')
    c.execute('DELETE FROM context_terms WHERE card=?',(key,))
    if op=='remove':
        c.execute('DELETE FROM paired WHERE card=?',(key,))
        c.execute('DELETE FROM contexts WHERE card=?',(key,))
    if op in ('approve','resume'):
        settings=c.execute('SELECT scene,focus FROM contexts WHERE card=?',(key,)).fetchone()
        check(settings,'缺少情境说明')
        terms={(w[:2],key,i) for i,s in enumerate(settings) for w in parse(s)}
        for a,b in c.execute('SELECT a,b FROM paired WHERE card=?',(key,)):
            terms.update(((a[:2],key,0),(b[:2],key,1)))
        c.executemany('INSERT INTO context_terms VALUES(?,?,?)',sorted(terms))

def different(text,left,right):
    a=[(m.start(),m.end()) for w in left for m in re.finditer(w,text)]
    return any(j<=m.start() or m.end()<=i for w in right for m in re.finditer(w,text) for i,j in a)

# A short grammatical bridge is allowed between paired expressions. Unknown
# nouns, new agents, actions and locations in that gap should not join them.
# Refuse to silently assign an unrelated prefix or trailing object to the user.
LEAD=re.compile(r'(?:我|每回|每次|平时|平常|通常|一般|习惯|常常|经常|平日|每逢|想|请问|记得|还|在|做|用|把|上次|那次|上回|那回|当时|以前|这次|今天|昨天|昨晚|现在|\s)*')
TAIL=re.compile(r'(?:呢|呀|啊|吗|嘛|了|好|合适|里|儿|排|种|多|些|一点|的粉|压低|时怎么做|时|的时候|[？?。\s])*')
BRIDGE=re.compile(r'(?:时|的时候|时候|我|平时|平常|一般|控制|戴|带|哪支|调|通常|习惯|喜欢|常常|经常|'
                  r'要|应该|会|用|拿|把|该|选|挑|哪种|哪个|哪款|什么|多|的|怎么|如何|'
                  r'怎样|都|来|先|再|想|听|看|去|在|有|用来|需要|出门|可以|是|能|才|'
                  r'现在|那次|上次|每次|也|最|比较|适合|合适|这件事|方面|\s)*')
# A complete trailing question, never a free-form suffix. A relative
# ordering is a cue for a reference, not proof of when something happened.
FOLLOWUP=re.compile(r'(?:时|的时候)?(?:要紧吗|(?:要|该|应该)?(?:怎么|如何|怎样)(?:弄|做|处理)(?:呢|呀|啊)?)[？?。\s]*')
def paired_match(q,a,b):
    # One occurrence per cue. Avoid picking a convenient crossing out of
    # multiple mentions, or attaching an answer to another clause.
    if q.count(a)!=1 or q.count(b)!=1:return False
    i,j=q.index(a),q.index(b)
    if i>j:i,j,a,b=j,i,b,a
    if i+len(a)>j:return False
    tail=q[j+len(b):]
    if not LEAD.fullmatch(WHEN.sub("",q[:i])):return False
    if not (TAIL.fullmatch(tail) or FOLLOWUP.fullmatch(tail)):return False
    gap=q[i+len(a):j].strip()
    if len(gap)>14:return False
    if re.search('[,，]',gap):
        # Fronted topic, trailing time condition, or direct continuation.
        parts=re.split('[,，]',gap)
        if len(parts)!=2:return False
        l,r=map(str.strip,parts)
        if not ((l in ('这件事','这事','方面') and r.startswith('我')) or
                (q[j+len(b):].strip('？?。 ') in ('时','的时候') and not r) or
                (l in ('时','的时候') and r.startswith(('我','怎么','如何','用什么')) or
                (l in ('时','的时候') and not r and FOLLOWUP.fullmatch(tail)))):
            return False
        gap=l+r
    if gap in ('这事我','这事我在','这事我平时'):return True
    if re.fullmatch(r'前(?:我)?(?:总|通常|一般|每次|总是)(?:要|会|得)',gap):return True
    return bool(BRIDGE.fullmatch(gap))

def lookup(c,q,ref,event,indexed=True,expand=None):
    s=norm(q)
    if (len(q)>96 or blocked(q) or STRICT.search(q) or adaptive.intent(q) or adaptive.shifted(q)
        or QUANTITY.search(WHEN.sub('',q)) or re.search(r'[。!?！？;；][^。!?！？;；]',q.strip())
        or GUARD.search(s) or NUMBER.search(s) or not re.search('我|记得|回顾|想起|[呢吗]|[?？]',q)):
        return None
    # Only the local owner can request a speculative vocabulary.
    extra=expand(s) if expand else {}
    if expand and not extra:return None
    if indexed:
        ids=[set(),set()]
        for clause,args in postings.batches(postings.grams(s+"".join(extra))):
            for k,axis in c.execute('SELECT card,axis FROM context_terms WHERE cue IN '+clause,args):
                ids[axis].add(k)
        both=ids[0]&ids[1]
        if not both:return None
    else:both={r[0] for r in c.execute('SELECT card FROM contexts')}
    matched=[]
    proposals={}
    paired={}
    for clause,args in postings.batches(both):
        for key,i,a,b in c.execute('SELECT card,id,a,b FROM paired WHERE card IN '+clause+' ORDER BY id',args):
            if paired_match(q.lower(),a,b):paired.setdefault(key,i)
        for r in c.execute("""SELECT cards.id,rev,note,origin,who,horizon,happened,scene,focus,avoid
                FROM contexts JOIN cards ON cards.id=contexts.card WHERE cards.status='active'
                AND cards.lane='context' AND cards.id IN """+clause,args):
            if any(w in s for w in r['avoid'].split('|')):continue
            axes=[r[name].split('|') for name in ('scene','focus')]
            additions=[]
            for axis in axes:
                found=[] if any(w in s for w in axis) else sorted({v for w in axis for v in extra.get(w,())})
                axis.extend(found)
                additions.append(found)
            if different(s,*axes) or (not expand and r['id'] in paired):
                matched.append(r)
                proposals[r['id']]=additions
    if not matched:return None
    def ask(msg):return dict(state='weak',decision='abstain',facts=[],hint=msg)
    dates=WHEN.findall(q)
    if dates==['昨晚']:
        from datetime import timedelta
        from .logic import day
        event=(day(ref)-timedelta(days=1)).isoformat()
    past=bool(PAST.search(q) or '那夜' in q)
    now=bool(NOW.search(q))
    usual=bool(HABIT.search(q))
    if (len(dates)>1 or (dates and not event and dates!=['上次']) or
        re.search(r'上个|去年|上周|上月|前几|星期|周末|年初|此前几|本月|上礼拜|\d+月|前年|礼拜|周[一二三四五六日天]',WHEN.sub('',q))):
        return ask('请给出一个明确的日期。')
    dated=bool(dates and event and (dates!=['今天'] or past or RECALL.search(q)))
    if dated and event>ref:return ask('不能用未来日期证明已经发生的事。')
    if (past or dated) and (usual or (now and event!=ref)):
        return ask('想查那一次，还是平时的约定？')
    if past and now:return ask('请把当时和现在分开问。')
    once=[r for r in matched if r['horizon']=='once' and r['happened']<=ref]
    if dated:once=[r for r in once if r['happened']==event]
    ongoing=[r for r in matched if r['horizon']=='usual']
    if dated or past:
        found=once
    elif usual or now:
        found=ongoing
    elif RECALL.search(q):
        found=once+ongoing
    else:found=ongoing
    if not found:return ask('没有确认过这个范围的记录，请核对这次的意思。')
    latest=False
    if past and not dated and re.findall(r'上次|上回|那次|那天|那回|当时|以前|之前|当初|曾经|那夜',q) in (['上次'],['上回']):
        if re.search(r'上上|再上|前一次|这之前|之后|上一次|最近几',q):
            return ask('请给出明确日期。')
        newest=max(row['happened'] for row in found)
        found=[row for row in found if row['happened']==newest]
        latest=True
    if len(found)>1:return ask('有多条适用的记录，请补充日期或更具体的情境。')
    r=found[0]
    if expand:
        left,right=proposals[r['id']]
        words=left+right
        if not words or len(set(words))!=len(words) or any(w in r['avoid'].split('|') for w in words):return None
        if len(left)+len(r['scene'].split('|'))>8 or len(right)+len(r['focus'].split('|'))>8:return None
        return dict(id=r['id'],rev=r['rev'],scene=left,focus=right,horizon=r['horizon'])
    single=r['horizon']=='once'
    out={k:r[k] for k in ('id','rev','note','origin','who','horizon')}
    out.update(kind='owner',lane='context',via='scene_focus',on_day=r['happened'])
    if r['id'] in paired and not different(s,r['scene'].split('|'),r['focus'].split('|')):
        out.update(via='paired',pair_id=paired[r['id']])
    if latest:
        return dict(state='partial',decision='reference_only',facts=[],references=[out],
                    hint='仅是已确认记录中最近的一天，不能证明实际最后一次，也不能视为习惯或授权。')
    return dict(state='partial',decision='reference_only',facts=[],references=[out],
                hint=('只记载这一次，不能当作长期习惯或本次要求。' if single else
                      '只适用于已确认的同类情境，本轮要求优先。')+'这条记录不授予行动权限。')
