"""Opt-in, owner-controlled, lossless cold storage for standalone daily cards."""
import json
import time
import zlib
from collections import Counter
from .logic import check, tag_keys, validate, tags
from . import followup


def exists(c,table):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()


def ready(c):
    c.execute("""CREATE TABLE IF NOT EXISTS aging(
               card INTEGER PRIMARY KEY,rev INTEGER,days INTEGER,last_used INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS cold(
               card INTEGER PRIMARY KEY,rev INTEGER,packed BLOB,stored INTEGER,raw_bytes INTEGER)""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS retention_deleted AFTER DELETE ON cards
               BEGIN DELETE FROM cold WHERE card=OLD.id;
                     DELETE FROM aging WHERE card=OLD.id; END""")
    c.execute("""CREATE TRIGGER IF NOT EXISTS retention_revision AFTER UPDATE OF rev ON cards
               BEGIN DELETE FROM aging WHERE card=OLD.id; END""")


def duplicates(c):
    counts=Counter()
    for row in c.execute("SELECT tags FROM cards WHERE lane='daily' AND status IN ('active','pending','paused')"):
        counts.update(set(tag_keys(row[0])))
    return {key for key,n in counts.items() if n>1}


def eligible(c,row,shared):
    k=row['id']
    if (row['status']!='active' or row['lane']!='daily' or row['topic']!='custom'
            or row['kind'] not in ('owner','auto','proposal') or row['parent'] or row['on_day']
            or shared.intersection(tag_keys(row['tags'])) or followup.touches(c,k)):
        return False
    for table,clause in (('cards','parent=?'),('aliases','card=?'),('links','src=? OR dest=?'),
                         ('separate','a=? OR b=?'),('versions','card=?'),('card_context','card=?'),
                         ('requests','card=?'),('activity','card=?')):
        if exists(c,table) and c.execute('SELECT 1 FROM '+table+' WHERE '+clause+' LIMIT 1',
                                          (k,)*clause.count('?')).fetchone():
            return False
    return True


def _pack(db,c,row):
    k,rev=row['id'],row['rev']+1
    raw=json.dumps([row['note'],row['tags'],row['origin'],row['lenses']],
                   ensure_ascii=False,separators=(',',':')).encode()
    packed=zlib.compress(raw,9)
    c.execute('INSERT INTO cold VALUES(?,?,?,?,?)',(k,rev,packed,int(time.time()),len(raw)))
    c.execute("""UPDATE cards SET rev=?,status='archived',note='',tags='',origin='',lenses=''
                 WHERE id=?""",(rev,k))
    db.audit(c,'archive',k,rev)
    return dict(id=k,rev=rev,raw_bytes=len(raw),stored_bytes=len(packed))


class Retention:
    def __init__(self,db):
        check(db.scope=='private' and db.owner=='offline-pilot')
        self.db=db

    def watch(self,k,rev,days):
        """The clock starts now, never from a guessed last access."""
        check(type(days) is int and (days==0 or 30<=days<=3650))
        with self.db.tx(True) as c:
            ready(c)
            row=self.db.get(c,k,rev)
            if days:
                check(eligible(c,row,duplicates(c)),'仅可选择无冲突的独立日常卡')
                c.execute('INSERT OR REPLACE INTO aging VALUES(?,?,?,?)',(k,rev,days,int(time.time())))
            else:
                c.execute('DELETE FROM aging WHERE card=?',(k,))
            self.db.audit(c,'aging-'+str(days),k,rev)

    def touch(self,result):
        """Only record IDs actually presented by an enabled host."""
        items=result.get('facts',[])+result.get('references',[])
        pairs=[(int(time.time()),r['id'],r['rev']) for r in items if 'id' in r and 'rev' in r]
        if pairs:
            with self.db.tx(True) as c:
                if exists(c,'aging'):
                    c.executemany('UPDATE aging SET last_used=max(last_used,?) WHERE card=? AND rev=?',pairs)

    def sweep(self,*,apply=False):
        check(type(apply) is bool)
        with self.db.tx(apply) as c:
            if not exists(c,'aging'):
                return []
            rows=c.execute("""SELECT a.* FROM cards a JOIN aging b ON a.id=b.card AND a.rev=b.rev
                WHERE b.last_used+86400*b.days<=? ORDER BY b.last_used,a.id""",(int(time.time()),)).fetchall()
            if not rows:
                return []
            shared=duplicates(c)
            out=[]
            for row in rows:
                if eligible(c,row,shared):
                    out.append(_pack(self.db,c,row) if apply else dict(id=row['id'],rev=row['rev']))
                    if len(out)==100:
                        break
            return out

    def archive(self,k,rev):
        with self.db.tx(True) as c:
            ready(c)
            row=self.db.get(c,k,rev)
            check(eligible(c,row,duplicates(c)),'须先处理关联、修订或同标签冲突')
            return _pack(self.db,c,row)

    def restore(self,k,rev):
        with self.db.tx(True) as c:
            check(self.db.get(c,k,rev)['status']=='archived')
            check(c.execute("SELECT count(*) FROM cards WHERE status='pending'").fetchone()[0]<100)
            cold=c.execute('SELECT packed,raw_bytes FROM cold WHERE card=? AND rev=?',(k,rev)).fetchone()
            check(cold and 0<cold[1]<=16384)
            try:
                z=zlib.decompressobj()
                raw=z.decompress(cold[0],16385)
                check(z.eof and not z.unused_data and len(raw)==cold[1])
                note,labels,origin,lenses=json.loads(raw)
                validate(note)
                tags(labels)
                if origin:validate(origin,90)
                if lenses:validate(lenses,500)
            except (zlib.error,TypeError,ValueError) as e:
                raise ValueError('归档损坏，原记录未改动') from e
            # Restored text always goes back through explicit owner review.
            c.execute("""UPDATE cards SET note=?,tags=?,origin=?,lenses=?,rev=rev+1,
                         status='pending',kind='owner' WHERE id=?""",(note,labels,origin,lenses,k))
            c.execute('DELETE FROM cold WHERE card=?',(k,))
            self.db.audit(c,'restore-pending',k,rev+1)
            return dict(id=k,rev=rev+1,status='pending')
