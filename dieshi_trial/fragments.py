"""Conservative Chinese fragment matching across independent approved examples."""
from collections import defaultdict
import re
from .phrases import clean,score

STOP=frozenset('你我的了嘛吗那这个些啊把被台有能再记得上是出一呢还在也用就着很给请旧好什么和种里来去到想起靠过让它哪次曾会只又封子')
GUARD=re.compile('不|未|没有|没|要是|别|猜|可能|转述|买|推荐|帮我|翻译|教我|写作|编个|别人|同事|据说|有人|同学|同伴|亲戚|邻居|家人|爸|妈|姐姐|妹妹|哥哥|弟弟|朋友|客户|同桌|同屋|网友|他|她|假如|假设|如果|例子|故事|小说|授权|安排|提醒|还是|或是|或者|并非|而非|别的|换成|如何|怎么|谁的|是不是')
def letters(text):
    return set(re.findall('[一-鿿]',text)).difference(STOP)

def votes(text,rows,eligible,excluded):
    if len(text)>48 or GUARD.search(clean(text)):
        return {}
    # Do not stitch different clauses together into a single observation.
    pieces=[(s,letters(s)) for s in re.split(r'[，,。；;！？?!、\n]',text)]
    pieces=[(s,bag) for s,bag in pieces if 3<=len(bag)<=14]
    if not pieces:return {}
    groups=defaultdict(list)
    for c in rows.values():
        k=c['parent']
        if (c['kind']=='paraphrase' and k in eligible and k not in excluded
                and c['status']=='active' and c['parent_rev']==eligible[k]['rev']):
            groups[k].append(c)
    results={}
    for k,sets in groups.items():
        if len(sets)<2:continue
        negatives=[letters(x) for c in sets for x in c['negative'].split('|')]
        veto=set().union(*negatives)
        positives=[(c,[letters(x) for x in c['positive'].split('|')]) for c in sets]
        for clause,piece in pieces:
            # One close example plus a different example from another set.
            # The shared anchor must never occur in any contrast example.
            if any(len(piece & n)>=3 for n in negatives):continue
            sources=defaultdict(dict)
            # A fixed compound ending repeated on both cards is a weak
            # identifier. Require the pivot to have different companions.
            shared={}
            for _,examples in positives:
                for p in examples:
                    for a in piece & p:
                        shared[a]=shared.get(a,p) & p

            for c,examples in positives:
                for p in examples:
                    overlap=piece & p
                    for a in overlap-veto:
                        sources[a].setdefault(c['id'],set()).add(frozenset(p))
            # If one group contributes only one character, the other
            # must explain the entire clause or a strong contiguous phrase.
            strong={(c['id'],frozenset(p)) for c,examples in positives
                    for p,s in zip(examples,c['positive'].split('|'))
                    if piece<=p or score(clause,s)>=430}
            for anchor in sorted(sources):
                support=sources[anchor]
                if len(support)<2:continue
                for i,words in support.items():
                    close={w for w in words if len(w & piece)>=3}
                    if not close:continue
                    def corroborates(others):
                        # For an anchor tied to a contrast character, require
                        # complementary details and near-complete coverage.
                        for x in close-others:
                            for y in others-words:
                                if shared[anchor] & veto:
                                    covered=(x|y)&piece
                                    if (len(covered)>=4 and len(covered-veto)>=2
                                        and 5*len(covered)>=4*len(piece) and len(y & piece)>=2
                                        and (x-y)&piece and (y-x)&piece):
                                        return True
                                elif (i,x) in strong or len(y & piece)>=2:
                                    return True
                        return False
                    other=next((j for j,others in support.items() if i!=j and corroborates(others)),None)
                    if other is None:continue
                    refs=[{'id':c['id'],'rev':c['rev']} for c in sets if c['id'] in (i,other)]
                    results[k]=('fragments',dict(refs[-1],support=refs))
                    break
                if k in results:break
            if k in results:break
    return results


def paired_spans(text, rows, eligible, excluded):
    """Two independent, non-overlapping cues in one clause, with negative vetoes."""
    from .phrases import features
    if (len(text)>64 or GUARD.search(clean(text))
            or re.search(r'[，,；;。！？?!、]',text.rstrip('。！？?!'))):
        return {}
    query=features(text)
    found={}
    by_parent=defaultdict(list)
    for c in rows.values():
        k=c['parent']
        if c['kind']=='paraphrase' and k in eligible and k not in excluded:
            by_parent[k].append(c)
    for k,sets in by_parent.items():
        negatives=set().union(*(features(s) for c in sets for s in c['negative'].split('|')))
        if any(len(letters(x))>=2 for x in negatives & query):
            continue
        for c in sets:
            # Require distinct content words, not merely two spellings of one term.
            matches=[{x for x in features(s) & query if len(letters(x))>=2}
                     for s in c['positive'].split('|')]
            if any(letters(a).isdisjoint(letters(b)) and len(a)+len(b)>=5
                   for i,left in enumerate(matches) for right in matches[:i]
                   for a in left-right for b in right-left):
                found[k]=('paired_spans',c)
    return found
