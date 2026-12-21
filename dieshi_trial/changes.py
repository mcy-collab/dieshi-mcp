"""Candidate corrections, scoped to an opt-in synthetic private pilot."""
from .logic import check,validate,blocked,tags
from .rehearsal import TrialView

def enable(db):
    check(db.scope=='private' and db.owner=='offline-pilot')
    with db.tx(True) as c:
        c.execute("""CREATE TABLE IF NOT EXISTS requests(
          ticket INTEGER PRIMARY KEY AUTOINCREMENT, card INTEGER, rev INTEGER,
          note TEXT NOT NULL, tags TEXT NOT NULL, UNIQUE(card,rev,note,tags))""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS expire_request AFTER UPDATE OF rev ON cards
                     WHEN NEW.rev != OLD.rev BEGIN DELETE FROM requests WHERE card=OLD.id; END""")
        c.execute("""CREATE TRIGGER IF NOT EXISTS remove_request AFTER DELETE ON cards
                     BEGIN DELETE FROM requests WHERE card=OLD.id; END""")

def eligible(db,c,k,rev):
    check(type(k) is type(rev) is int and 0<k<2**62 and 0<rev<2**62)
    r=db.get(c,k,rev)
    check(r['status']=='active' and not r['parent'] and r['lane']=='daily'
          and r['topic']=='custom' and r['kind'] in ('owner','proposal','auto'))
    return r

def request(db,id,rev,note,tags_text):
    note=validate(note)
    t=tags(tags_text)
    check(not blocked(note) and not blocked(t))
    with db.tx(True) as c:
        row=eligible(db,c,id,rev)
        check((note,t)!=(row['note'],row['tags']))
        args=(id,rev,note,t)
        old=c.execute('SELECT ticket FROM requests WHERE card=? AND rev=? AND note=? AND tags=?',args).fetchone()
        if old:return dict(ticket=old[0],status='pending')
        check(c.execute('SELECT count(*) FROM requests').fetchone()[0]<100)
        n=c.execute('INSERT INTO requests(card,rev,note,tags) VALUES(?,?,?,?)',args).lastrowid
        db.audit(c,'request-'+str(n),id,rev)
        return dict(ticket=n,status='pending')

def review(db,ticket,accept):
    check(type(ticket) is int and type(accept) is bool)
    with db.tx(True) as c:
        r=c.execute('SELECT * FROM requests WHERE ticket=?',(ticket,)).fetchone()
        check(r,'申请已过期或已处理')
        k,v=r['card'],r['rev']
        eligible(db,c,k,v)
        c.execute('DELETE FROM requests WHERE ticket=?',(ticket,))
        if accept:
            # Same transaction as normal owner evolution including dependent invalidation.
            TrialView(db,c).manage('evolve',k,v,r['note'],r['tags'])
        db.audit(c,('accepted-' if accept else 'declined-')+str(ticket),k,v+int(accept))
        return dict(id=k,rev=v+int(accept),accepted=accept)
