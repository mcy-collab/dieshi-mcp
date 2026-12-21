"""Private, read-only fallback. Classes identify topics, never user facts."""
import json, math, re
from . import _asset
from .phrases import GUARD, NEGATION, PREFIX, clean, score
from .logic import STRICT, WHEN, blocked, norm
from .trails import singles,terms
from .evidence import intent

CENTERS=json.loads(_asset('centroids.json'))
def weight(t):
    return 5 if len(t)==2 else 1
LENGTH={k:math.sqrt(sum(weight(t)*n*n for t,n in v.items())) for k,v in CENTERS.items()}
def label(text):
    s=clean(text)
    tokens=set(s)|{s[i:i+2] for i in range(len(s)-1)}
    if not tokens:return None
    size=math.sqrt(sum(weight(t) for t in tokens))
    values=[]
    for k,v in CENTERS.items():
        shared=tokens.intersection(v)
        val=sum(weight(t)*v[t] for t in shared)/(size*LENGTH[k])
        values.append((val,k,shared))
    (top,k,shared),(second,_,_)=sorted(values,reverse=True)[:2]
    support={t for t in shared if len(t)==2}
    distractors={t for t in tokens if len(t)==2 and t in CENTERS['other']}
    if len(distractors)>len(support) and len(distractors)>=3:return None
    if k=='other' or top<(.105 if len(support)>=2 else .16) or top-second<.055:return None
    if sum(len(t)==2 for t in shared)<1 or len(shared)<4:return None
    return k

# This exception is deliberately narrow. It never changes observation or
# storage filters. Only a complete, first-person preference can qualify.
AUTONOMY=re.compile(r'(?:我)?(?:不想|不喜欢|讨厌|反感|不愿意?)(?:让)?(?:别人|其他人|他人|人家)(?:擅自)?(?:替我|帮我|给我)(?:定|决定|选择|选|安排|做主)(?:去哪儿?|去哪里|目的地|路线|行程|一切)?[。！？?]?')
def preference(q):
    text=PREFIX.sub('',q.strip(),1)
    return bool(AUTONOMY.fullmatch(text) or re.fullmatch(r'我?(?:真的|很|特别)?(?:不喜欢|不想|不愿意?)被(?:安排|安排好|决定)(?:一切|行程|去哪儿?|路线)?[。！？?]?',text))
def question(q):
    t=q.strip()
    if len(t)>120 or WHEN.search(t) or STRICT.search(t) or intent(t):return ''
    if preference(q):
        return re.sub('(?:不喜欢|不想|不愿意?)被','讨厌被',PREFIX.sub('',t,1))
    if blocked(t) or NEGATION.search(t) or GUARD.search(t):return ''
    if re.search('请你|帮我选|替我挑|帮我定|不想|不喜欢|不愿|不让|不需要|别替|别帮|拒绝|他人|转述|假如|假设|如果|创作一|帮我写|教程|报价|购买|多少钱|哪种好|图片加载|正门|大门|打印机|电脑键盘|游戏键盘|轴体|输入法',t):return ''
    if PREFIX.match(t):return PREFIX.sub('',t,1).strip()
    if re.search(r'我(?:那|的|拆|以前|想起|记得|为什|怎么)|还记得|帮我回顾|帮我梳理|[呢吗][？?。]?$|怎么回事|[？?]$',t):
        return t
    return ''

def infer(q,rows,pool,out,model=True,encoder=None,combine=True):
    text=question(q)
    if not text:return None
    eligible={k:c for k,c in pool.items() if not c['parent'] and c['kind'] not in ('report','lesson') and singles(c)}
    evidence={}
    excluded=set()
    contrasts={}
    spans={w for w in terms(text) if len(w)>=4}
    concept=label(text) if model else None
    for k,c in eligible.items():
        if spans.intersection(terms(c['note'])):
            evidence[k]=('body',None)
    for c in rows.values():
        k=c['parent']
        if c['kind']!='paraphrase' or k not in eligible or eligible[k]['rev']!=c['parent_rev']:continue
        pos=c['positive'].split('|')
        neg=c['negative'].split('|')
        high=max(score(text,s) for s in pos)
        low=max(score(text,s) for s in neg)
        contrasts[k]=max(contrasts.get(k,0),low)
        if low>=400 and high-low<165:
            excluded.add(k)
        if concept and any(label(s)==concept for s in neg):excluded.add(k)
        if high>=430 and high-low>=165:
            previous=evidence.get(k)
            if previous is None or (previous[0]=='examples' and high>previous[2]):
                evidence[k]=('examples',c,high)
        elif concept and sum(label(s)==concept for s in pos)>=2:
            evidence.setdefault(k,('centroid',c))
    # A weaker contrast in a second set cannot erase the first set's warning.
    for k,item in list(evidence.items()):
        if item[0]=='examples':
            if item[2]-contrasts[k]<165:
                del evidence[k]
            else:evidence[k]=item[:2]
    for k in excluded:evidence.pop(k,None)
    if model and combine and encoder is None and not evidence:
        from .fragments import votes as combine_votes
        evidence=combine_votes(text,rows,eligible,excluded)
        if not evidence and not shifted(q):
            from .fragments import paired_spans
            evidence=paired_spans(text,rows,eligible,excluded)
    if not evidence and encoder is not None:
        from .encoder import votes
        sets=[c for c in rows.values() if c['kind']=='paraphrase' and c['parent'] in eligible and c['parent'] not in excluded]
        evidence={k:('encoder',c) for k,c in votes(encoder,text,sets).items()}
    if not evidence:return None
    k=next(iter(evidence))
    parent=eligible[k]
    if len(evidence)>1 or any(singles(c)==singles(parent) and norm(c['note'])!=norm(parent['note']) for c in eligible.values()):
        out.update(state='weak',decision='abstain',hint='有多条相似记录，请限定具体场景。')
        return out
    via,example=evidence[k]
    ref={key:parent[key] for key in ('id','rev','note','kind','on_day')}
    ref['via']=via
    if via=='fragments':ref['support']=example['support']
    if example:ref.update(example_set=example['id'],example_rev=example['rev'])
    out.update(state='partial',decision='reference_only',references=[ref],
               hint='关联记录仅作线索，请核对语境。不能由此推断意愿、原因或授权。')
    return out

# Statements do not require question syntax. They must match approved
# examples directly. A topic prediction or a body fragment is insufficient.
DECLINE=re.compile(r'(?:别|不想|不愿|不要|不许|不准|拒绝|勿|不必|不用|停止|无需|不希望|别再|禁止|请勿|先不|不允许).{0,7}(?:查|翻|找|搜|检索|回忆|回顾|提起|调用|读取|读.{0,3}记忆|记住|记忆|旧事|追溯|提醒|保存)|(?:关闭|关掉|停用).{0,3}记忆')
def denied(q):
    return bool(DECLINE.search(clean(q)) or '不查' in clean(q))

def declaration(q):
    s=q.strip()
    if (len(s)>72 or len(s)<4 or PREFIX.match(s) or blocked(s) or WHEN.search(s)
        or STRICT.search(s) or intent(s) or NEGATION.search(s) or GUARD.search(s)):
        return ''
    a=clean(s)
    if (not a or denied(s) or re.search('他|她|对方|人家|朋友|同事|同学|家人|大家|妈妈|别人|有人|说过|说的|说我|听说|转述|觉得你|你|咱|我们|假如|假设|要是|如果|还是|或许|可能|也许|帮忙|帮我|请|安排一下|别替|拒绝|忘了|打算|举个例|文章|反话|过去|以前|曾经|当时|其实是|这句话|什么意思|怎么写|编个|台词|书里|但|然而|改了|现在却|反而|相反|不再|并非|没|未必|不太|从来|假的|开玩笑|玩笑|相反|不见得',a)
        or re.search(r"""['“”‘’「」《》:：]""",s)):return ''
    # Keep only explicit present-tense aversion, not an inverted preference.
    if '不' in re.sub('合不上|看不全|关不紧','',a) and not re.fullmatch(r'我?(?:很|特别|真的|真)?(?:不喜欢|不想|不愿意?)被[^不]+',a):
        return ''
    return s

def expressed(q,rows,pool,out):
    text=declaration(q)
    if not text:return None
    ranked={}
    for c in rows.values():
        k=c['parent']
        if c['kind']!='paraphrase' or k not in pool or pool[k]['rev']!=c['parent_rev']:continue
        pos=max(score(text,x) for x in c['positive'].split('|'))
        neg=max(score(text,x) for x in c['negative'].split('|'))
        best,bad,prior=ranked.get(k,(-1,-1,None))
        ranked[k]=(max(best,pos),max(bad,neg),c if pos>best else prior)
    found=[k for k,(p,n,_) in ranked.items() if p>=720 and p-n>=240]
    if not found:return None
    k=found[0]
    parent=pool[k]
    sig=singles(parent)
    if len(found)>1 or (sig and any(singles(c)==sig and norm(c['note'])!=norm(parent['note'])
                                for c in pool.values() if not c['parent'])):
        out.update(state='weak',decision='abstain',hint='有多条相似记录，请先确认语境。')
        return out
    ex=ranked[k][2]
    ref={name:parent[name] for name in ('id','rev','note','kind','on_day')}
    ref.update(via='examples',example_set=ex['id'],example_rev=ex['rev'])
    out.update(state='partial',decision='reference_only',references=[ref],
               hint='关联记录仅作线索，请核对语境。不能由此推断意愿、原因或授权。')
    return out

def shifted(q):
    """Treat reported speech, a hypothetical or a reversal as unresolved."""
    a=clean(PREFIX.sub('',q.strip(),1))
    return bool(re.search(r'朋友|同事|同学|同桌|同伴|那个人|家人|爸妈|妈妈|爸爸|室友|闺蜜|妹妹|哥哥说|同事说|转述|假设|假如|如果|(?<!主)要是|倘若|假使|说的是|这句话|开玩笑|反话|从前|以前.*现在|过去.*现在|现在.*喜欢被|不再讨厌|不怎么讨厌|说反了|改主意|你讨厌|你不喜欢|你是不是|据说|文章里|书里|别人说|她|(?<!其)他',a)
                or re.search(r"""['“”‘’「」《》]""",q))
