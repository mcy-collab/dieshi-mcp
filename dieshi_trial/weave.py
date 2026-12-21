"""Small, auditable query expansion over confirmed tags. No inference is stored."""
import re
from .logic import norm, WHEN
from .evidence import intent

# Only exact, individual cues are eligible. A+B tags cannot be split for a match.
CARE = ('关心','牵挂','报平安','到家消息','陪伴','惦记','主动联系')
CHOICE = ('自主','独处','个人空间','自己决定','知情同意','选择权','决定权')
EXTRA = ('例外','条件变化','另有约定','改变主意')
JOIN = r'(?:与|和|跟|、|以及|还有|又要)'
PAIR = re.compile(r'串联[：:]([一-鿿a-zA-Z0-9]{2,16})[+＋]([一-鿿a-zA-Z0-9]{2,16})[？?。]?')
RELATION = re.compile(
    r'(?:爱(?:情)?|相爱|亲密|关心|陪伴|牵挂)(?:关系)?'+JOIN+
    r'(?:自由|自主|空间|独处|边界|选择权)')
REVERSE = re.compile(r'(?:自由|自主|独处|边界|选择权)'+JOIN+r'(?:爱|亲密|关心|陪伴|牵挂)')
TASK = re.compile('梳理|理解|总结|整理|分析|回顾|谈谈|聊聊|怎么看|怎么想|看法|观点|关系|联系|如何共存|怎么平衡|矛盾|冲突')
EXCLUDE = re.compile('自由职业|自由行|自由市场|爱因斯坦|恋爱游戏|写歌|写诗|写文案|写文章|创作|起名|歌词|电影|书名|诗歌|定义|百科|不要|不许|禁止|别用|别谈|不谈|跳过|仅查|只查|不准|排除|不涉及|不讨论|不分析|别分析|别说|天气|额度|重置')

def plan(q,scope):
    if WHEN.search(q) or intent(q) or len(q)>160:
        return
    q=re.sub(r'\s+','',q)
    p=PAIR.fullmatch(q)
    if p:
        a,b=p.groups()
        if norm(a)!=norm(b):
            return [(a,(a,)),(b,(b,))]
        return
    if scope!='private' or EXCLUDE.search(q) or not re.search('我|咱|自己',q):
        return
    if (RELATION.search(q) or REVERSE.search(q)) and TASK.search(q):
        return relationship_axes()


def relationship_axes():
    return [('关心与陪伴',CARE+('爱','爱情','亲密')),('自主与边界',CHOICE+('自由','边界')),('例外与条件',EXTRA)]


def weave(out,axes,pool,scope):
    """Sources must already be active, permitted and valid for this day."""
    buckets=[[] for _ in axes]
    keys={}
    for k,c in sorted(pool.items()):
        if c['parent'] or c['kind'] in ('report','lesson') or c['topic']=='tone':
            continue
        singles={norm(t) for t in re.split('[，,、；;]',c['tags']) if '+' not in t}
        for i,(_,terms) in enumerate(axes):
            cues=singles.intersection(map(norm,terms))
            if cues:
                buckets[i].append(k)
                keys[k,i]=sorted(cues)
    # Conditions alone cannot identify which subject the query concerns.
    if not any(buckets[:2]):
        out.update(state='miss',decision='abstain',hint='未找到相关的已确认线索。')
        return out
    # Extra conditions require an explicit subject cue on the SAME record.
    if len(axes)>2:
        buckets[2]=[k for k in buckets[2] if k in buckets[0] or k in buckets[1]]
    # Detect ambiguous versions before clipping results. Never elect a winner.
    seen={}
    for k in set().union(*buckets):
        c=pool[k]
        key=tuple(sorted(norm(t) for t in re.split('[，,、；;]',c['tags'])))
        if key in seen and seen[key]!=norm(c['note']):
            return dict(state='conflict',decision='abstain',facts=[],hint='同组标签有不同记录，请先核对。')
        seen[key]=norm(c['note'])
    # Round robin keeps a frequent topic from burying the other side.
    chosen=[]
    unique=set()
    for rank in range(max(map(len,buckets))):
        for bucket in buckets:
            if rank<len(bucket):
                k=bucket[rank]
                note=norm(pool[k]['note'])
                if note not in unique:
                    unique.add(note)
                    if len(chosen)<5:chosen.append(k)
    refs=[]
    for k in chosen:
        c=pool[k]
        record={'note':c['note'],'kind':c['kind'],'on_day':c['on_day']}
        if scope=='private':
            record.update(id=k,rev=c['rev'],cues=sorted({t for i in range(len(axes)) for t in keys.get((k,i),[])}))
        refs.append(record)
    coverage=[[j+1 for j,k in enumerate(chosen) if k in b] for b in buckets]
    missing=[axes[i][0] for i in (0,1) if not coverage[i]]
    limited=len(unique)>len(chosen)
    out.update(state='partial' if missing or limited or len(refs)<2 else 'related',
               decision='reference_only',references=refs,truncated=limited,
               hint='仅供对照。分别注明记录与推测，保留例外和分歧。不得当作本人原话或写回观点。')
    if scope=='private':
        out['groups']=[{'aspect':label,'sources':idx} for (label,_),idx in zip(axes,coverage)]
        out['missing']=missing
        if missing:
            out['follow_up']='关于'+missing[0]+'，还缺一个具体例子。'
        elif len(refs)<2:
            out['follow_up']='目前只有一条材料，还缺独立的例子。'
        elif limited:
            out['follow_up']='还有材料未展示，请缩小范围后再综合。'
        elif len(axes)>2 and coverage[2]:
            out['follow_up']='这些例外会在什么条件下成立？'
        else:
            out['follow_up']='这几件事，有没有不适用的情形？'
    return out
