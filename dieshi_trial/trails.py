"""One step of corpus-driven expansion for bounded retrospective requests."""
import re
from collections import defaultdict
from .logic import norm, WHEN, STRICT, SECRET
from .evidence import intent

REQUEST = re.compile(r'^(?:请)?(?:帮我|替我|给我|咱们|我们)?(?:回顾|复盘|梳理|回想)(?:一下|下)?[：:，, ]*(.+)')
EXPLICIT = re.compile(r'^沿线找[：:](.+)')
EXCLUDE = re.compile('只查|仅查|排除|跳过|别|不谈|不要|不看|不涉及|不讨论|不分析|不包括|写诗|编写|创作|写一|写篇|假如|假设|什么意思|定义|百科|凭空|多少|几点|几次|哪一天|真的吗|是否|有没有|是谁|为什么')
STOP = re.compile('(?:那|这|一)(?:只|个|件|张|条|本|把|台|双|套|种|次|段|份|枚|位|支|对)|我记得|我觉得|我之前|我当时|之前的|以前的|那时候|这件事|那件事|是什么|是什么时候|当时|怎么|上次|那次|这个|那个|有一次|帮我|一起|关于|后来|我们|一下|有点|经常|东西|特别|总是|还是|因为|所以|需要|问题|时候|喜欢|曾经|[的了和与在是也把我你他她]')
WORD = re.compile(r'[一-鿿]+|[a-z][a-z0-9_]{2,48}')

def request(q,scope):
    if len(q)>160 or intent(q) or WHEN.search(q) or EXCLUDE.search(q):
        return None
    s=q.strip()
    m=EXPLICIT.fullmatch(s)
    if not m and scope=='private' and not STRICT.search(s):
        m=REQUEST.fullmatch(s)
    return m[1].lower().strip() if m else None

def terms(text):
    """Contiguous spans within one clause. Never join across punctuation."""
    for part in STOP.split(text.lower()):
        for word in WORD.findall(part):
            if word.isascii():
                yield word
            else:
                for size in range(3,min(8,len(word))+1):
                    for i in range(len(word)-size+1):
                        yield word[i:i+size]

def singles(card):
    return {norm(t) for t in re.split('[，,、；;]',card['tags']) if '+' not in t}

def body_key(c):
    return norm(c['note'])

def longest(words):
    return min(words,key=lambda s:(-len(s),s))

def explore(text,out,pool,scope,separated):
    # Active, current, confirmed cards only. Exclude joint-only labels and
    # derived records. A shared tag does not authorize splitting an A+B label.
    query=set(terms(text))
    docs={}
    tags={}
    roots=[]
    for k,c in sorted(pool.items()):
        if c['parent'] or c['kind'] in ('lesson','report') or c['topic']=='tone':
            continue
        if SECRET.search(c['note']) or not singles(c):
            continue
        docs[k]=c
        tags[k]=singles(c)
        exact={t for t in tags[k] if t in text and not STOP.search(t) and
               (not t.isascii() or re.search(r'(?<![a-z0-9_])'+re.escape(t)+r'(?![a-z0-9_])',text))}
        spans=query.intersection(terms(c['note']))
        if exact or spans:
            cue=longest(exact or spans)
            roots.append((0 if exact else 1,-len(cue),k,cue))
    if not roots:
        out.update(state='miss',decision='abstain',hint='没有找到可核对的起点。请补一个当时用过的物件名、地点或短语。')
        return out
    def conflict():
        return dict(state='conflict',decision='abstain',facts=[],hint='同组标签有不同内容，先核对记录。')
    # Never choose between several versions silently, including versions
    # whose corrected text no longer shares a query term.
    versions=defaultdict(set)
    for k,c in docs.items():
        versions[frozenset(norm(t) for t in re.split('[，,、；;]',c['tags']))].add(body_key(c))
    def ambiguous(k):
        key=frozenset(norm(t) for t in re.split('[，,、；;]',docs[k]['tags']))
        return len(versions[key])>1
    paths=[]
    seen=set()
    for rank,_,k,cue in sorted(roots):
        if ambiguous(k):return conflict()
        key=body_key(docs[k])
        if key in seen:continue
        paths.append((k,'tag' if rank==0 else 'text',cue,None))
        seen.add(key)
    if len(paths)>5:
        return dict(state='partial',decision='abstain',facts=[],references=[],truncated=True,
                    hint='直接线索超过五份，请加一个限定条件。')
    # Only index features that occur in a root. Require a rare phrase of
    # at least four characters or an exact shared tag of at least three.
    def bridges(k):
        return ({t for t in terms(docs[k]['note']) if len(t)>=4} |
                {t for t in tags[k] if 3<=len(t)<=24 and WORD.fullmatch(t) and not STOP.search(t)})
    frontier=set().union(*(bridges(row[0]) for row in paths))
    occurrences=defaultdict(set)
    for k in docs:
        for t in frontier.intersection(bridges(k)):
            occurrences[t].add(k)
    next_steps={}
    for pos,(source,_,_,_) in enumerate(paths,1):
        for t in bridges(source):
            neighbors=occurrences[t]
            if len(neighbors)>3 or t in text:continue
            for k in neighbors:
                if (min(source,k),max(source,k)) in separated:continue
                key=body_key(docs[k])
                if key in seen:continue
                score=(len(neighbors),-len(t),pos,t,k)
                if key not in next_steps or score<next_steps[key]:
                    next_steps[key]=score
    limited=len(paths)+len(next_steps)>5
    for _,_,pos,t,k in sorted(next_steps.values()):
        if ambiguous(k):return conflict()
        if len(paths)<5:paths.append((k,'bridge',t,pos))
    refs=[]
    for k,via,cue,parent in paths:
        c=docs[k]
        record=dict(note=c['note'],on_day=c['on_day'],kind=c['kind'])
        if scope=='private':
            record.update(id=k,rev=c['rev'],via=via,cue=cue,source=parent)
        refs.append(record)
    any_step=any(p[-1] for p in paths)
    out.update(state='related' if any_step and not limited else 'partial',decision='reference_only',
               references=refs,truncated=limited,
               hint='这些是待核对的片段，不能据此认定同一事件、因果或个人观点。')
    if scope=='private':
        out['follow_up']=('线索太多，能再限定一个场景吗？' if limited else
            '这些片段说的是同一件事吗？' if any_step else '还能补充一个和这件事有关的具体细节吗？')
    return out
