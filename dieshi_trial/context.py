"""Owner-authored context, never inferred from word overlap. No raw text copies."""
from .logic import check
from . import followup

NATURES = ('fact','joke','hypothesis','emotion','promise','opinion')
RELATIONS = ('follows','resolves','revises','contradicts','motivates')


def enabled(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='card_context'").fetchone()


def annotate(db, card, rev, nature, *, after=None, relation=None):
    """Owner only. Bind one interpretation and optional incoming edge to revisions."""
    check(db.scope == 'private' and nature in NATURES)
    check((after is None and relation is None) or
          (type(after) is tuple and len(after)==2 and relation in RELATIONS))
    with db.tx(True) as c:
        for k,v in [(card,rev)] + ([after] if after else []):
            check(all(type(x) is int and 0<x<2**62 for x in (k,v)))
            r = db.get(c,k,v)
            check(r['lane']=='daily' and r['status']=='active' and r['topic']=='custom'
                  and not r['parent'] and r['kind'] not in ('report','lesson') and not r['on_day'])
        c.execute("""CREATE TABLE IF NOT EXISTS card_context(
                     card INTEGER PRIMARY KEY, rev INTEGER, nature TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS context_edges(
                     src INTEGER, dest INTEGER, src_rev INTEGER, dest_rev INTEGER,
                     relation TEXT, PRIMARY KEY(src,dest))""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS context_deleted AFTER DELETE ON cards
                     BEGIN DELETE FROM card_context WHERE card=OLD.id;
                     DELETE FROM context_edges WHERE src=OLD.id OR dest=OLD.id; END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS context_unlinked AFTER DELETE ON links
                     BEGIN DELETE FROM context_edges WHERE src=OLD.src AND dest=OLD.dest; END""")
        c.execute("INSERT OR REPLACE INTO card_context VALUES(?,?,?)",(card,rev,nature))
        if after:
            src,version = after
            # A follow-up may not point back into its own chronology.
            check(not c.execute("""WITH RECURSIVE reach(id) AS (
                SELECT ? UNION SELECT dest FROM context_edges JOIN reach ON src=reach.id)
                SELECT 1 FROM reach WHERE id=?""",(card,src)).fetchone(),'后续关联成环')
            db._link(c,src,version,card,rev)
            if followup.exists(c):
                c.execute('DELETE FROM link_review WHERE src=? AND dest=?',(src,card))
            c.execute('INSERT OR REPLACE INTO context_edges VALUES(?,?,?,?,?)',
                      (src,card,version,rev,relation))
        db.audit(c,'context-'+nature+('-'+relation if relation else ''),card,rev)


def cue_allowed(c,card,rev):
    if not enabled(c):
        return True
    row = c.execute('SELECT nature,rev FROM card_context WHERE card=?',(card,)).fetchone()
    return not row or (row['nature']=='fact' and row['rev']==rev)


def qualify(db,result):
    """Never expand the selection. Withhold incomplete or obsolete follow-ups."""
    rows = result.get('facts',[]) + result.get('references',[])
    if result.get('decision')=='abstain' or not rows or db.scope!='private' or result.get('route')=='external':
        return result
    selected = {r['id']:r['rev'] for r in rows if 'id' in r and 'rev' in r}
    marked = False
    with db.tx() as c:
        if not enabled(c):
            return result
        for item in rows:
            k = item.get('id')
            if k is None:
                continue
            row = c.execute('SELECT * FROM card_context WHERE card=?',(k,)).fetchone()
            if row:
                if row['rev']!=item['rev']:
                    return followup.hold()
                item['nature']=row['nature']
                marked=True
            for edge in c.execute('SELECT * FROM context_edges WHERE src=? OR dest=? ORDER BY src,dest',(k,k)):
                marked=True
                a,b = edge['src'], edge['dest']
                if edge['relation']=='contradicts':
                    return dict(state='conflict',facts=[],decision='abstain',hint='标注存在矛盾，请核对两次记录。')
                if a==k:
                    if selected.get(b)!=edge['dest_rev'] or selected.get(a)!=edge['src_rev']:
                        return followup.hold()
                    item.setdefault('later',[]).append(dict(id=b,relation=edge['relation']))
                    if edge['relation'] in ('revises','resolves','contradicts'):
                        item['historical']=True
                elif selected.get(b)!=edge['dest_rev']:
                    return followup.hold()
                else:
                    item.setdefault('earlier',[]).append(dict(id=a,relation=edge['relation']))
    if not marked:
        return result
    return dict(state='partial', decision='reference_only', route='context',
                facts=[],references=rows,
                hint='按标注区分语境，旧说法需结合后续，矛盾待核，承诺不代表已经完成。')
