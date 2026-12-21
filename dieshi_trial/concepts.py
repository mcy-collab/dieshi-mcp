"""Optional local concept groups. Neither unreviewed synonyms nor automatic writes."""
import re
from .logic import validate, blocked, check, norm, WHEN, STRICT
from . import adaptive, followup
from .governance import abstain


class Concepts:
    def __init__(self,groups):
        check(type(groups) in (tuple,list) and 1<=len(groups)<=128)
        seen=set()
        normalized=[]
        for group in groups:
            check(type(group) in (list,tuple) and 2<=len(group)<=16)
            terms=set()
            for word in group:
                word=validate(word,24).lower()
                check(re.fullmatch('[一-鿿a-z0-9]{2,24}',word) and not blocked(word)
                      and not adaptive.denied(word) and word not in seen)
                seen.add(word)
                terms.add(word)
            normalized.append(tuple(sorted(terms)))
        self.groups=tuple(sorted(normalized))
        self.terms={term:i for i,group in enumerate(self.groups) for term in group}
        self.pattern=re.compile('|'.join(sorted(self.terms,key=lambda w:(-len(w),w))))

    def find(self,text):
        return {self.terms[m[0]] for m in self.pattern.finditer(text.lower())}

    def equivalent_span(self,text,label):
        # Preserve literal fragments, multiplicity and order of compound labels.
        def tokens(s):
            out=[]
            pos=0
            for m in self.pattern.finditer(s):
                out.extend(s[pos:m.start()])
                out.append(self.terms[m[0]])
                pos=m.end()
            return out+list(s[pos:])
        hay,needle=tokens(text),tokens(label)
        return any(hay[i:i+len(needle)]==needle for i in range(len(hay)-len(needle)+1))

    def lookup(self,db,q):
        # A miss is not permission to override a refusal, a veto or a negative example.
        if (len(q)>120 or blocked(q) or WHEN.search(q) or STRICT.search(q)
                or adaptive.denied(q) or adaptive.intent(q) or adaptive.shifted(q)
                or re.search(r'不|没|未|无|勿|别|非|假如|如果|可能|也许|他|她|朋友|别人|[:：]',q)
                or not (adaptive.question(q) or adaptive.declaration(q))):
            return None
        terms=self.find(q)
        if len(terms)<2:
            return None
        with db.tx() as c:
            if c.execute('SELECT 1 FROM aliases WHERE phrase=? AND permit=0',(norm(q),)).fetchone():
                return None
            rows=c.execute("""SELECT a.id,a.rev,a.note,a.tags,b.id AS eid,b.rev AS erev,
                        b.positive,b.negative FROM cards b JOIN cards a
                        ON b.parent=a.id AND b.parent_rev=a.rev
                    WHERE a.status='active' AND b.status='active' AND b.kind='paraphrase'
                    AND a.lane='daily' AND a.kind NOT IN ('report','lesson') AND a.topic='custom'
                    AND a.parent IS NULL AND a.on_day='' ORDER BY b.id LIMIT 257""").fetchall()
            if len(rows)>256:
                return abstain('关联例句过多，请按明确主题查找。')
            found={}
            denied=set()
            for row in rows:
                if any(len(terms & self.find(s))>=2 or norm(s)==norm(q)
                       for s in row['negative'].split('|')):
                    denied.add(row['id'])
                matches=[terms & self.find(s) for s in row['positive'].split('|')]
                if any(len(a & b)>=2 for i,a in enumerate(matches) for b in matches[:i]):
                    found[row['id']]=row
            if not found:
                return None
            if len(found)>1 or denied.intersection(found):
                return abstain('概念有歧义或出现反例，请核对。')
            row=next(iter(found.values()))
            if followup.touches(c,row['id']):
                return followup.hold()
            from .logic import tag_keys
            from .store import today
            labels=set(tag_keys(row['tags']))
            for other in c.execute("""SELECT tags FROM cards WHERE id<>? AND status='active'
                    AND lane='daily' AND (on_day='' OR on_day=?)""",(row['id'],today())):
                if labels.intersection(tag_keys(other[0])):
                    return abstain('同标签还有其他记录，请核对。')
        ref=dict(id=row['id'],rev=row['rev'],note=row['note'],via='concepts',
                 example_set=row['eid'],example_rev=row['erev'])
        return dict(state='partial',decision='reference_only',facts=[],references=[ref],
                    route='concepts',hint='经核准例句找到的相似线索，不能据此推断事实或意愿。')
