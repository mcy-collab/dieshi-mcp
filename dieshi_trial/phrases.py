"""Approved contrast examples. Matching uses lexical similarity to examples, never truth scores."""
import re
from .logic import validate, blocked, check, WHEN, STRICT
from .evidence import intent

PREFIX = re.compile(r'^(?:换句话找|沿线找)[:：]')
RETRO = re.compile(r'^(?:请)?(?:帮我|替我|给我|咱们|我们)?(?:回顾|复盘|梳理|回想)(?:一下|下)?[：:，, ]*')
REFLECT = re.compile(r'^(?:我(?:到底|究竟)?为什[么麼]|为什么我|还记得我|记得我|我怎么会|我为啥)')
GUARD = re.compile('帮我安排|请你安排|请安排|替我安排|给我安排|交给你|你来定|帮我订|帮我买|请执行|发给|授权|帮我写|排除|跳过|仅查|只查|不谈|不要|别查|写诗|假如|假设|几点|多少|哪一天|转告|他为什么|她为什么')
NEGATION = re.compile('并不|没那么|不再|从不|没说|未曾|未必|并非|不讨厌|不反感|不介意|不排斥|不抗拒|没有讨厌|喜欢被|乐意被|愿意被|并没有|不是|没觉得|不觉得')
def clean(text):
    return ''.join(re.findall('[一-鿿a-z0-9]',text.lower()))

def examples(text):
    validate(text,240)
    values=[v.strip() for v in text.split('|')]
    check(1<=len(values)<=5 and all(3<=len(clean(s))<=56 and not blocked(s) for s in values),
          '每组一至五个短例子，每例3至56个有效字符，不得含受限内容')
    return values

def validate_set(pos,neg):
    p,n=examples(pos),examples(neg)
    check(len(p)>=2,'至少提供两种正例')
    check(len({clean(s) for s in p+n})==len(p)+len(n),'正反例不可重叠或重复')
    return '|'.join(p),'|'.join(n)

def features(text):
    x=clean(text)
    return {x[i:i+w] for w in (2,3) for i in range(len(x)-w+1)}

def score(query,example):
    return compare(features(query),features(example))

def compare(a,b):
    overlap=len(a & b)
    if overlap<3:return 0
    # Similarity (per mille) rewards coverage of the shorter phrase, but
    # discounts a short fragment embedded in a much longer sentence.
    return (3000*overlap)//(2*min(len(a),len(b))+max(len(a),len(b)))

def subject(q,scope):
    if scope!='private' or len(q)>120 or WHEN.search(q) or intent(q) or GUARD.search(q) or NEGATION.search(q):return ''
    s=q.strip()
    if PREFIX.match(s):return PREFIX.sub('',s,1).strip()
    if scope=='private' and not STRICT.search(s):
        if RETRO.match(s):return RETRO.sub('',s,1).strip()
        if REFLECT.search(s):return s
    return ''

DELEGATE = re.compile('帮我安排|请你安排|请安排|替我安排|给我安排|交给你|你来定|帮我订|帮我买')

def blocked_parents(q,rows,scope):
    # Guard only covered parents. A broad tag such as “安排” can otherwise
    # reintroduce a memory on a delegated task or reversal of preference.
    if scope!='private' or len(q)>120 or intent(q) or WHEN.search(q):return set()
    if not (DELEGATE.search(q) or NEGATION.search(q)):return set()
    query=features(q)
    return {c['parent'] for c in rows.values() if c['kind']=='paraphrase'
            and any(compare(query,features(s))>=400
                    for s in (c['positive']+'|'+c['negative']).split('|'))}

def match(q,rows,scope,out,direct=()):
    text=subject(q,scope)
    if not text:return None
    ranked={}
    negatives={}
    query=features(text)
    for c in rows.values():
        if c['kind']!='paraphrase':continue
        parent=rows.get(c['parent'])
        if not parent or parent['rev']!=c['parent_rev'] or parent['topic']=='tone':continue
        k=parent['id']
        neg=max(compare(query,features(s)) for s in c['negative'].split('|'))
        negatives[k]=max(negatives.get(k,0),neg)
        pos=max(compare(query,features(s)) for s in c['positive'].split('|'))
        if pos<430:continue
        prior=ranked.get(k)
        if prior is None or pos>prior[0]:
            ranked[k]=(pos,c,parent)
    # Strong negatives with no positive also block a lexical fallback.
    clash=any(negatives.get(k,0)>=600 and
              (k not in ranked or ranked[k][0]-negatives[k]<165) for k in direct)
    if not ranked and not clash:return None
    choices=sorted([(pos,k) for k,(pos,c,p) in ranked.items() if pos-negatives[k]>=165],reverse=True)
    if clash or not choices or (len(choices)>1 and choices[0][0]-choices[1][0]<120):
        out.update(state='weak',decision='abstain',hint='有多种读法，请补充一个场景再判断。')
        return out
    k=choices[0][1]
    _,c,parent=ranked[k]
    r=dict(note=parent['note'],on_day=parent['on_day'],kind=parent['kind'])
    if scope=='private':
        r.update(id=k,rev=parent['rev'],via='examples',example_set=c['id'],example_rev=c['rev'])
    out.update(state='partial',decision='reference_only',references=[r],
               hint='按已确认例句找到一条可能有关的记录。不要断言原因、本人立场或当前授权。')
    return out
