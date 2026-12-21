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
