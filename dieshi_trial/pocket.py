"""Bounded owner projections for the local mobile layout. No batch bypass."""
import json
from .logic import check, validate
from . import inbox
from .retention import Retention,exists
from .journal import _evidence
from .port import MemoryPort
from .budget import totals


def _number(x):
    check(type(x) is int and 0<x<2**62)
    return x


def _notes(c):
    if not exists(c,'shared_notes'):
        return []
    items=[]
    for r in c.execute("""SELECT r.* FROM reflections r JOIN shared_notes s
            USING(topic,peer,rev) WHERE stage!='withdrawn' AND rev=(
            SELECT max(rev) FROM reflections WHERE topic=r.topic AND peer=r.peer)
            ORDER BY r.created DESC LIMIT 50"""):
        if all(_evidence(c,(r['topic'],r['peer']),k,v) for k,v in json.loads(r['evidence'])):
            items.append({k:r[k] for k in ('topic','rev','note','stage','created')})
    return items


def _list(c,p):
    status=p.get('status','active')
    check(status in ('active','pending','paused','archived'))
    cursor=p.get('cursor',0)
    check(type(cursor) is int and 0<=cursor<2**62)
    q=p.get('q','')
    if q!='':
        q=validate(q,80)
    items=[dict(r) for r in c.execute("""SELECT id,rev,status,note,tags,seen,kind,who,origin
           FROM cards WHERE lane='daily' AND status=? AND topic='custom' AND parent IS NULL
           AND kind IN ('proposal','auto','owner') AND (?=0 OR id<?)
           AND (instr(lower(note),lower(?)) OR instr(lower(tags),lower(?)))
           ORDER BY id DESC LIMIT 21""",(status,cursor,cursor,q,q))]
    more=len(items)>20
    items=items[:20]
    if status=='pending':
        queue={r['id']:r for r in inbox.inspect(c)}
        for item in items:
            item['review']=queue[item['id']]
    if exists(c,'aging'):
        for row in items:
            aging=c.execute('SELECT days FROM aging WHERE card=?',(row['id'],)).fetchone()
            row['days']=aging[0] if aging else 0
    if exists(c,'card_context'):
        for row in items:
            a=c.execute('SELECT nature,rev FROM card_context WHERE card=?',(row['id'],)).fetchone()
            if a:
                row['nature']=a[0] if a[1]==row['rev'] else 'expired'
    return dict(items=items,more=more)


def _timeline(c,key):
    ids={key}
    edges=[]
    for _ in range(2):
        for k in sorted(ids):
            for edge in c.execute('SELECT src,dest FROM links WHERE src=? OR dest=? LIMIT 21',(k,k)):
                ids.update(edge)
                check(len(ids)<=20,'关联较多，请在桌面端核对')
                if list(edge) not in edges:
                    edges.append(list(edge))
    result=[]
    for k in ids:
        r=c.execute("""SELECT id,rev,seen,note,status FROM cards WHERE id=? AND lane='daily'
                     AND status IN ('active','paused','pending')""",(k,)).fetchone()
        if r:
            result.append(dict(r))
            for v in c.execute('SELECT rev,note FROM versions WHERE card=? ORDER BY rev DESC LIMIT 10',(k,)):
                result.append(dict(id=k,seen=r['seen'],status='history',**dict(v)))
    return dict(items=sorted(result,key=lambda r:(r['seen'],r['id'],r['rev'])),edges=edges)


def dispatch(db,p):
    check(db.scope=='private' and db.owner=='offline-pilot' and type(p) is dict)
    op=p['op']
    if op=='metrics':
        return totals(db)
    if op=='explain':
        return MemoryPort(db,'diagnostic','pocket').explain(validate(p['q'],120))
    if op=='batch':
        check(type(p['selected']) is list and 1<=len(p['selected'])<=20)
        for r in p['selected']:
            check(type(r) is dict and r.get('topic')=='custom')
            _number(r['id'])
            _number(r['rev'])
        return inbox.approve(db,p['selected'])
    if op in ('cards','journal','timeline'):
        with db.tx() as c:
            if op=='cards':
                return _list(c,p)
            if op=='journal':
                return dict(items=_notes(c))
            return _timeline(c,_number(p['id']))
    k,rev=_number(p['id']),_number(p['rev'])
    with db.tx() as c:
        row=db.get(c,k,rev)
        check(row['lane']=='daily' and row['topic']=='custom' and row['parent'] is None
              and row['kind'] in ('proposal','auto','owner'))
    if op=='watch':
        return Retention(db).watch(k,rev,p['days'])
    if op=='annotate':
        return db.annotate(k,rev,p['nature'])
    if op in ('archive','restore'):
        return getattr(Retention(db),op)(k,rev)
    if op=='remove':
        check(p.get('confirm')==str(k),'请核对删除编号')
    if op=='edit':
        check(row['status'] in ('pending','active'))
        return db.manage('evolve' if row['status']=='active' else 'correct',k,rev,
                         validate(p['note']),validate(p['tags'],160))
    check(op in ('approve','pause','resume','remove'))
    return db.manage(op,k,rev)
