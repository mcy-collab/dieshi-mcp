"""Owner review of directed links after edits. Never copy old card text."""
from .logic import check


def exists(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='link_review'").fetchone()


def suspend(c, card):
    if not c.execute("SELECT 1 FROM links WHERE src=? OR dest=?", (card, card)).fetchone():
        return
    c.execute("""CREATE TABLE IF NOT EXISTS link_review(
                 src INTEGER NOT NULL, dest INTEGER NOT NULL, PRIMARY KEY(src,dest))""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS purge_link_review AFTER DELETE ON cards
                 BEGIN DELETE FROM link_review WHERE src=OLD.id OR dest=OLD.id; END""")
    c.execute("""INSERT OR IGNORE INTO link_review
                 SELECT src,dest FROM links WHERE src=? OR dest=?""", (card, card))


def waiting(c):
    if not exists(c):
        return set()
    return {r[0] for r in c.execute("SELECT src FROM link_review UNION SELECT dest FROM link_review")}


def held(c, ids):
    """Check selected internal IDs before formatting, within the caller's snapshot."""
    return not waiting(c).isdisjoint(ids)


def hold():
    return dict(state='weak', decision='abstain', facts=[],
                hint='后续关联有修订待核，暂不据此下结论。')


def unresolved(refs, pool, waiting_ids):
    """Match the same read snapshot, including work results without public IDs."""
    if not waiting_ids:
        return False
    for ref in refs:
        if 'id' in ref:
            if ref['id'] in waiting_ids:
                return True
        elif any(k in pool and pool[k]['note'] == ref.get('note') for k in waiting_ids):
            return True
    return False


def touches(c, card):
    """Standalone suggestions require both ends to be free of pending edges."""
    return bool(exists(c) and c.execute(
        'SELECT 1 FROM link_review WHERE src=? OR dest=? LIMIT 1', (card, card)).fetchone())


def review_queue(db):
    with db.tx() as c:
        if not exists(c):
            return dict(ready=[], paused=0)
        paused = c.execute("""SELECT count(*) FROM link_review l
            JOIN cards a ON a.id=l.src JOIN cards b ON b.id=l.dest
            WHERE a.status='paused' OR b.status='paused'""").fetchone()[0]
        ready = [dict(r) for r in c.execute("""
            SELECT a.id AS id,a.rev,a.note,b.id AS dest,b.rev AS dest_rev,b.note AS following
            FROM link_review l JOIN cards a ON a.id=l.src JOIN cards b ON b.id=l.dest
            WHERE a.status='active' AND b.status='active' ORDER BY a.id,b.id""")]
    return dict(ready=ready, paused=paused)


def pending(db):
    return review_queue(db)['ready']


def resolve(db, k, rev, dest, dest_rev, keep):
    check(type(keep) is bool)
    check(all(type(x) is int and 0 < x < 2**62 for x in (k, rev, dest, dest_rev)))
    with db.tx(True) as c:
        check(exists(c) and c.execute("DELETE FROM link_review WHERE src=? AND dest=?",
                                      (k, dest)).rowcount == 1, '关联已处理')
        if keep:
            db._link(c, k, rev, dest, dest_rev)
        else:
            for i, r in ((k, rev), (dest, dest_rev)):
                check(db.get(c, i, r)['status'] == 'active')
            db.audit(c, 'unlink-to-'+str(dest), k, rev)
        return dict(linked=keep)
