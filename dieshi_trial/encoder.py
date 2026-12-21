"""Optional per-store in-process encoder. Never loads weights, tools or URLs."""
import math
from .logic import check

def vector(xs):
    a=tuple(float(x) for x in xs)
    check(2<=len(a)<=4096)
    length=math.sqrt(sum(x*x for x in a))
    check(math.isfinite(length) and length>0)
    return tuple(x/length for x in a)

def votes(encode,text,sets):
    # A new snapshot is embedded as a batch. No history or plaintext cache.
    # Require two positives in one exercise, and check ALL active veto examples.
    inputs=[text]
    groups=[]
    for c in sets:
        i=len(inputs)
        inputs.extend(c['positive'].split('|'))
        j=len(inputs)
        inputs.extend(c['negative'].split('|'))
        if len(inputs)>256:return {}
        groups.append((i,j,len(inputs),c))
    if not groups:return {}
    try:
        vs=[vector(x) for x in encode(inputs)]
        check(len(vs)==len(inputs) and len({len(v) for v in vs})==1)
        scores=[sum(x*y for x,y in zip(vs[0],v)) for v in vs]
        deny=set()
        found={}
        for i,j,n,c in groups:
            key=c['parent']
            pos=sorted(scores[i:j])[-2]
            neg=max(scores[j:n])
            if neg>=.8:deny.add(key)
            if pos>=.84 and pos-neg>=.18:found[key]=c
        return {k:c for k,c in found.items() if k not in deny}
    except Exception:
        return {}


class LocalVectors:
    """Small, trusted in-memory word vectors. No file loader or inference service."""
    def __init__(self, words):
        import re
        from .logic import validate, blocked
        check(type(words) is dict and 2 <= len(words) <= 4096)
        data = {}
        for token, values in words.items():
            word = validate(token,32).lower()
            check(re.fullmatch('[一-鿿a-z0-9]{2,32}',word) and not blocked(word) and word not in data)
            check(type(values) in (list,tuple) and 2 <= len(values) <= 512
                  and all(type(x) in (int,float) and abs(x)<=1e12 for x in values))
            data[word] = vector(values)
        check(len({len(v) for v in data.values()}) == 1)
        self._data = data
        self._pattern = re.compile('|'.join(sorted(data,key=lambda s:(-len(s),s))))

    @classmethod
    def from_groups(cls, groups):
        """Make a sparse concept basis locally, without downloaded model weights."""
        from .concepts import Concepts
        vocab=Concepts(groups)
        n=len(vocab.groups)
        check(n>=2)
        return cls({word:[int(i==index) for i in range(n)]
                    for word,index in vocab.terms.items()})

    def __call__(self,texts):
        # A missing negative is unsafe, so reject the entire batch on OOV.
        for text in texts:
            keys = set(self._pattern.findall(text.lower()))
            check(len(keys)>=2, '词向量覆盖不足')
            yield tuple(map(sum,zip(*(self._data[k] for k in sorted(keys)))))
