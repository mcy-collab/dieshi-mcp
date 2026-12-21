"""Transactional shortlist for ordinary daily reads. Source rows still decide."""
import re,json
from . import fragments
from .logic import hits,norm,classify,BROAD,check
from . import phrases,adaptive,trails
DDL="""
CREATE TABLE dirty(card INTEGER PRIMARY KEY);
CREATE TABLE trail_stale(card INTEGER PRIMARY KEY);
CREATE TRIGGER mark_trail AFTER INSERT ON dirty BEGIN INSERT OR IGNORE INTO trail_stale VALUES(NEW.card); END;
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
        out.update('r'+t[:3] for t in trails.terms(row['note']))
        out.update('r'+t[:3] for t in trails.singles(row) if len(t)>=3)
    return out

class TooBroad(Exception):
    pass


def trail_ready(c):
    # Older stores and stores written by an older client use the full scan.
    return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trail_stale'").fetchone()
                and not c.execute('SELECT 1 FROM trail_stale LIMIT 1').fetchone())


def sync(c):
    for (k,) in c.execute('SELECT card FROM dirty'):
        c.execute('DELETE FROM cues WHERE card=?',(k,))
        row=c.execute("SELECT * FROM cards WHERE id=? AND lane='daily' AND status='active'",(k,)).fetchone()
        if row:c.executemany('INSERT INTO cues VALUES(?,?)',[(key,k) for key in sorted(keys(row))])
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='trail_stale'").fetchone():
        c.execute('DELETE FROM trail_stale WHERE card IN (SELECT card FROM dirty)')
    c.execute('DELETE FROM dirty')

def batches(items):
    items=sorted(items)
    for i in range(0,len(items),450):
        part=items[i:i+450]
        yield '('+','.join(['?']*len(part))+')',part

def shortlist(c,q,date,warm=False,graph=False,trail=None):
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
    code=trail and re.fullmatch(r'[一-鿿]{0,2}([a-z]+[0-9]{3,18})(?:的事)?[。?？]?',trail)
    exact=set()
    if (code and len(code[1])<=48 and set(trails.terms(trail))=={code[1]}
            and not phrases.DELEGATE.search(q) and not phrases.NEGATION.search(q)):
        # Full tags are covered by the t keys. For an ASCII body term we
        # can filter its prefix posting in SQL before hydrating any rows.
        prefix='b'+code[1][:4]
        search.discard(prefix)
        for (k,) in c.execute("""SELECT a.id FROM cues i JOIN cards a ON i.card=a.id
                    WHERE i.cue=? AND instr(lower(a.note),?)>0""",(prefix,code[1])):
            exact.add(k)
            if len(exact)>1500:raise TooBroad
    elif trail:
        code=None
        search.update('r'+t[:3] for t in trails.terms(trail))
    def lookup(items):
        ids=set()
        for clause,params in batches(items):
            for (key,) in c.execute('SELECT card FROM cues WHERE cue IN '+clause,params):
                ids.add(key)
                if trail and len(ids)>1500:
                    raise TooBroad
        return ids
    rows={}
    def fetch(ids,col='id'):
        for clause,params in batches(ids):
            for r in c.execute("SELECT * FROM cards WHERE "+col+" IN "+clause+
                             " AND status='active' AND lane='daily' AND (on_day='' OR on_day=?)",[*params,date]):
                rows[r['id']]=dict(r)
    fetch(lookup(search)|exact)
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
    if code:
        fetch(_identifier_bridges(c,rows,trail,date)-rows.keys())
    elif trail:
        # Match every possible root, one bridge hop, then all conflicting versions.
        # Only narrow the pool. Actual matches still require the original rules.
        frontier=set()
        for row in rows.values():
            if row['parent'] or row['kind'] in ('lesson','report','paraphrase'):
                continue
            frontier.update('r'+w[:3] for w in trails.terms(row['note']) if len(w)>=4)
            frontier.update('r'+w[:3] for w in trails.singles(row) if len(w)>=3)
        fetch(lookup(frontier)-rows.keys())
    if trail or t or adaptive.declaration(q):
        fetch(lookup({signature(r) for r in rows.values() if not r['parent'] and trails.singles(r)}))
    fetch({r['id'] for r in rows.values() if not r['parent']},'parent')
    # A linked lesson may itself have a matching tag. Revalidate its parent.
    ordered=dict(sorted(rows.items()))
    return (ordered,sorted(edges)) if graph else ordered


def _identifier_bridges(c, rows, text, date):
    """Keep all rare bridges. Four eligible witnesses prove a term is too common.

    Only used for plain identifiers where no phrase exclusion can prune a
    witness. Never cap root matches, conflicts or a potentially rare bridge.
    """
    def bridges(r):
        if (r['parent'] or r['kind'] in ('lesson','report','paraphrase')
                or r['topic']=='tone' or trails.SECRET.search(r['note']) or not trails.singles(r)):
            return set()
        return ({w for w in trails.terms(r['note']) if len(w)>=4} |
                {w for w in trails.singles(r) if 3<=len(w)<=24
                 and trails.WORD.fullmatch(w) and not trails.STOP.search(w)})
    words=set()
    for r in rows.values():
        words.update(w for w in bridges(r) if w not in text)
    if len(words)>128:
        raise TooBroad
    ids=set()
    for w in words:
        count=0
        for r in c.execute("""SELECT a.* FROM cues i JOIN cards a ON i.card=a.id
                 WHERE i.cue=? AND a.lane='daily' AND a.status='active'
                 AND (a.on_day='' OR a.on_day=?)""",('r'+w[:3],date)):
            if w in bridges(r):
                ids.add(r['id'])
                count+=1
                if count==4:
                    break
    return ids


def review_rows(c, axes, date):
    """Complete superset of weave's single-tag matches, including late conflicts.

    A compound tag can produce a false positive in the t index. weave still
    checks the original tag, revision and eligibility. Never LIMIT candidates.
    """
    cues = {'t' + norm(term)[:8] for _, terms in axes for term in terms}
    rows = {}
    for clause, params in batches(cues):
        sql = """SELECT a.* FROM cards a WHERE a.id IN
                 (SELECT card FROM cues WHERE cue IN """ + clause + """)
                 AND a.status='active' AND a.lane='daily'
                 AND (a.on_day='' OR a.on_day=?)"""
        for row in c.execute(sql, [*params, date]):
            rows[row['id']] = dict(row)
    return rows
