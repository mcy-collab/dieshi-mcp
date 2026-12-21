"""Transactional shortlist for ordinary daily reads. Source rows still decide."""
import re,json
from . import fragments
from .logic import hits,norm,classify,BROAD,check
from . import phrases,adaptive,trails
DDL="""
CREATE TABLE dirty(card INTEGER PRIMARY KEY);
CREATE TABLE cues(cue TEXT,card INTEGER,PRIMARY KEY(cue,card)) WITHOUT ROWID;
CREATE INDEX cues_card ON cues(card);
CREATE INDEX child_lookup ON cards(parent,status);
CREATE TRIGGER mark_insert AFTER INSERT ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(NEW.id); END;
CREATE TRIGGER mark_update AFTER UPDATE ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(NEW.id); END;
CREATE TRIGGER mark_delete AFTER DELETE ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(OLD.id); END;
"""
def grams(x):
    return {x[i:i+2] for i in range(len(x)-1)}
def body(s):
    return {'b'+w[:4] for w in trails.terms(s) if len(w)>=4}
def signature(row):
    return 's'+json.dumps(sorted(trails.singles(row)),ensure_ascii=False)
def keys(row):
    if row['kind']=='paraphrase':
        out={'h'+ch for ch in fragments.letters(row['positive'])}
        for s in (row['positive']+'|'+row['negative']).split('|'):
            out.update('e'+x for x in grams(phrases.clean(s)))
            concept=adaptive.label(s)
            if concept:out.add('c'+concept)
        return out
    out={'t'+norm(g.split('+')[0])[:8] for g in re.split('[,，、;；]',row['tags'])}
    if row['topic'] in BROAD:out.add('m'+row['topic'])
    if row['topic']=='tone':out.add('tone')
    if not row['parent'] and trails.singles(row):
        out.add(signature(row))
        out.update(body(row['note']))
    return out

def sync(c):
    for (k,) in c.execute('SELECT card FROM dirty'):
        c.execute('DELETE FROM cues WHERE card=?',(k,))
        row=c.execute("SELECT * FROM cards WHERE id=? AND lane='daily' AND status='active'",(k,)).fetchone()
        if row:c.executemany('INSERT INTO cues VALUES(?,?)',[(key,k) for key in sorted(keys(row))])
    c.execute('DELETE FROM dirty')

def batches(items):
    items=sorted(items)
    for i in range(0,len(items),450):
        part=items[i:i+450]
        yield '('+','.join(['?']*len(part))+')',part

def shortlist(c,q,date,warm=False,graph=False):
    s=norm(q)
    search={'t'+s[i:i+w] for w in range(2,9) for i in range(len(s)-w+1)}
    topic=classify(q)
    if topic in BROAD:search.add('m'+topic)
    if warm:search.add('tone')
    search.update('e'+x for x in grams(phrases.clean(q)))
    t=adaptive.question(q)
    if t:
        search.update('h'+ch for ch in fragments.letters(t))
        search.update(body(t))
        search.update('e'+x for x in grams(phrases.clean(t)))
        concept=adaptive.label(t)
        if concept:search.add('c'+concept)
    def lookup(items):
        ids=set()
        for clause,params in batches(items):
            ids.update(x[0] for x in c.execute('SELECT card FROM cues WHERE cue IN '+clause,params))
        return ids
    rows={}
    def fetch(ids,col='id'):
        for clause,params in batches(ids):
            for r in c.execute("SELECT * FROM cards WHERE "+col+" IN "+clause+
                             " AND status='active' AND lane='daily' AND (on_day='' OR on_day=?)",[*params,date]):
                rows[r['id']]=dict(r)
    fetch(lookup(search))
    fetch({r['parent'] for r in rows.values() if r['parent']})
    edges=set()
    if graph:
        front={k for k,r in rows.items() if r['kind']!='paraphrase' and r['topic']!='tone'
               and (hits(q,r['tags']) or (topic in BROAD and r['topic']==topic))}
        visited=set()
        for _ in range(2):
            following=set()
            for clause,params in batches(front):
                for a,b in c.execute('SELECT src,dest FROM links WHERE src IN '+clause,params):
                    edges.add((a,b))
                    following.add(b)
            visited.update(front)
            front=following-visited
            fetch(front-rows.keys())
        fetch({r['parent'] for r in rows.values() if r['parent']})
    if t or adaptive.declaration(q):
        fetch(lookup({signature(r) for r in rows.values() if not r['parent'] and trails.singles(r)}))
    fetch({r['id'] for r in rows.values() if not r['parent']},'parent')
    # A linked lesson may itself have a matching tag. Revalidate its parent.
    ordered=dict(sorted(rows.items()))
    return (ordered,sorted(edges)) if graph else ordered
