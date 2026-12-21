"""Conservative retrieval by owner-described relations, independent of domain nouns."""
import json,re,unicodedata
from . import followup
from .logic import check,validate,blocked,WHEN
from .evidence import intent

DDL="""
CREATE TABLE patterns(source INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE triggers(prefix TEXT,source INTEGER,PRIMARY KEY(prefix,source));
CREATE INDEX trigger_cleanup ON triggers(source);
"""
def fold(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',s).lower())

def parse(raw):
    check(type(raw) is dict and set(raw)=={'roles','requires','reject'})
    used=set()
    out={}
    def words(items):
        check(type(items) is list and 1<=len(items)<=20)
        items=[fold(validate(x,24)) for x in items]
        for x in items:
            check(re.fullmatch(r'[a-z0-9一-鿿]{2,24}',x) and x not in used,'条件词须唯一且至少两个字')
            used.add(x)
        return items
    for part,limit in [('roles',4),('requires',2)]:
        group=raw[part]
        check(type(group) is dict and (2 if part=='roles' else 1)<=len(group)<=limit)
        out[part]={validate(label,20):words(items) for label,items in group.items()}
        check(len(group)==len(out[part]))
    check(not out['roles'].keys() & out['requires'].keys())
    out['reject']=words(raw['reject'])
    return out

def register(c,key,rule):
    if rule is None:return
    c.execute('INSERT INTO patterns VALUES(?,?)',(key,json.dumps(rule,ensure_ascii=False)))
    starts={w[:2] for w in next(iter(rule['roles'].values()))}
    c.executemany('INSERT INTO triggers VALUES(?,?)',[(prefix,key) for prefix in sorted(starts)])

def remove(c,key):
    c.execute('DELETE FROM patterns WHERE source=?',(key,))
    c.execute('DELETE FROM triggers WHERE source=?',(key,))

def match(text,groups):
    # Greedy longest disjoint spans. A single phrase cannot supply two roles.
    taken=set()
    found={}
    for label,options in groups.items():
        for word in sorted(options,key=len,reverse=True):
            for m in re.finditer(re.escape(word),text):
                span=set(range(*m.span()))
                if not span & taken:
                    taken.update(span)
                    found[label]=word
                    break
            if label in found:break
    return found

def lookup(c,q,today):
    s=fold(q)
    miss=dict(state='miss',facts=[])
    if (len(s)>110 or len(s)<6 or blocked(s) or WHEN.search(s) or intent(s)
        or re.search('我|她|(?<!其)他|谁|多少|几点|隐私|不查|不准查|无需查|勿查|关掉|不希望|别.{0,4}检索',s)):
        return dict(state='skip',facts=[])
    parts=sorted(set(s[i:i+2] for i in range(len(s)-1)))
    sql="""SELECT DISTINCT p.source,p.body,a.origin,a.note,a.rev,b.id,b.note AS learned,b.rev AS version,
        h.expires,h.exclusions FROM triggers t JOIN patterns p ON p.source=t.source
        JOIN shelf h ON h.card=p.source JOIN cards a ON a.id=p.source
        JOIN marks m ON m.source=a.id AND m.source_rev=a.rev
        JOIN cards b ON b.id=m.card AND b.parent=a.id AND b.parent_rev=a.rev
        WHERE a.status='active' AND b.status='active' AND h.expires>=?
        AND t.prefix IN ("""+','.join('?'*len(parts))+')'
    candidates=[]
    for row in c.execute(sql,[today,*parts]):
        rule=json.loads(row['body'])
        slots=match(s,{**rule['roles'],**rule['requires']})
        if rule['roles'].keys()<=slots.keys():
            candidates.append((row,rule,slots))
            if len(candidates)>1:
                return dict(state='conflict',decision='abstain',facts=[],hint='有多种解释，请分开描述每个问题。')
    if not candidates:return miss
    row,rule,slots=candidates[0]
    if followup.held(c,(row['source'],row['id'])):return followup.hold()
    out=dict(state='weak',decision='abstain',route='transfer',facts=[],bindings=slots)
    if any(fold(x) in s for x in rule['reject']+json.loads(row['exclusions'])):
        return dict(out,reason='excluded',hint='有条件超出已学方法的适用范围。')
    # A narrowly scoped dislike can be an explicit role, never erase a
    # negation of the prerequisite or a later withdrawal.
    rest=s
    for name in rule['roles']:
        if slots[name] in ('明确说过不喜欢','说过不喜欢'):
            rest=rest.replace(slots[name],'',1)
    if re.search('不|没|无|非|未|有可能|可能|或许|假设|也许|是否|能否|是不是|如果|还是|或者|并非|不确定|吗|而非|大概|难道|据说|改口|撤回|说反了|拒绝了所有|再也|开玩笑|假如|并不|(?<!排)除了|取消|拒绝了提醒|拒绝了推荐|拒绝了建议',rest):
        return dict(out,reason='uncertain',hint='请先确认这些条件是否确实成立。')
    missing=[name for name in rule['requires'] if name not in slots]
    if missing:
        return dict(out,reason='missing',hint='还需确认：'+'、'.join(missing)+'？',missing=missing)
    return dict(out,state='partial',decision='reference_only',hint='按共同条件找到旧方法，仅供对照，请核实新场景。',
        references=[dict(id=row['source'],rev=row['rev'],origin=row['origin'],note=row['note'],
                         expires=row['expires'],kind='source',lane='course'),
                    dict(id=row['id'],rev=row['version'],source_id=row['source'],note=row['learned'],
                         kind='lesson',lane='course')])
