"""Owner-approved pointers to a trusted, read-only host projection."""
import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Protocol

from . import adaptive
from .governance import abstain
from .logic import blocked, check, hits, norm, tags, validate, WHEN


class MemoryBackend(Protocol):
    def fetch(self, namespace: str, key: str) -> tuple[str,str]:
        """Resolve one opaque key to (revision, note) or raise if unavailable."""
        ...


class SQLiteBackend:
    """Fixed schema, read-only. Point only at a host-authorized export."""
    def __init__(self, path):
        p=Path(path)
        check(p.is_absolute() and p.is_file() and not p.is_symlink())
        self.uri=p.as_uri()+'?mode=ro'

    def fetch(self, namespace, key):
        c=sqlite3.connect(self.uri,uri=True,timeout=.3)
        try:
            c.execute('PRAGMA trusted_schema=OFF')
            c.execute('PRAGMA query_only=ON')
            rows=c.execute("""SELECT revision,note FROM dieshi_export
                WHERE namespace COLLATE BINARY=? AND source_key COLLATE BINARY=? LIMIT 2""",
                (namespace,key)).fetchall()
            check(len(rows)==1)
            return rows[0]
        finally:
            c.close()


def token(s):
    check(type(s) is str and re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}',s))
    return validate(s,80)


def digest(note):
    return hashlib.sha256(note.encode()).hexdigest()


class ReferenceIndex:
    """Construct only in the trusted host, one binding per private store."""
    def __init__(self,db,namespace,backend,*,_attach=True):
        check(db.scope=='private' and db.owner=='offline-pilot' and callable(backend.fetch))
        self.db,self.namespace,self.backend=db,token(namespace),backend
        with db.tx(True) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS external_refs(
                id INTEGER PRIMARY KEY AUTOINCREMENT, namespace TEXT NOT NULL, source_key TEXT NOT NULL,
                revision TEXT NOT NULL, fingerprint TEXT NOT NULL, tags TEXT NOT NULL,
                rev INTEGER NOT NULL, status TEXT NOT NULL, UNIQUE(namespace,source_key))""")
        if _attach:
            db.external=self

    def _read(self,key):
        version,note=self.backend.fetch(self.namespace,token(key))
        check(type(note) is str and not blocked(note))
        return token(version),validate(note,500)

    def stage(self, entries):
        """Atomic batch, never approve. Text stays in the source."""
        check(type(entries) is list and 0<len(entries)<=100)
        inputs=[]
        seen=set()
        for key,label in entries:
            check(key not in seen and not blocked(label))
            seen.add(key)
            version,note=self._read(key)
            inputs.append((self.namespace,key,version,digest(note),tags(label)))
        ids=[]
        with self.db.tx(True) as c:
            for ns,key,v,fp,label in inputs:
                row=c.execute('SELECT * FROM external_refs WHERE namespace=? AND source_key=?',
                              (ns,key)).fetchone()
                if not row:
                    k=c.execute("""INSERT INTO external_refs(namespace,source_key,revision,fingerprint,tags,rev,status)
                        VALUES(?,?,?,?,?,1,'pending')""",(ns,key,v,fp,label)).lastrowid
                    self.db.audit(c,'external-stage',k,1)
                else:
                    k=row['id']
                    if (row['revision'],row['fingerprint'],row['tags'])!=(v,fp,label):
                        c.execute("""UPDATE external_refs SET revision=?,fingerprint=?,tags=?,
                            status='pending',rev=rev+1 WHERE id=?""",(v,fp,label,k))
                        self.db.audit(c,'external-stage',k,row['rev']+1)
                ids.append(k)
            check(c.execute("SELECT count(*) FROM external_refs WHERE status='pending'").fetchone()[0]<=100)
        return ids

    def _row(self,k):
        check(type(k) is int and k>0)
        with self.db.tx() as c:
            row=c.execute('SELECT * FROM external_refs WHERE namespace=? AND id=?',
                          (self.namespace,k)).fetchone()
            check(row)
            return dict(row)

    def entries(self):
        """Owner-only listing; no text retrieval."""
        with self.db.tx() as c:
            return [dict(r) for r in c.execute("""SELECT id,source_key,revision,tags,status,rev
                FROM external_refs WHERE namespace=? ORDER BY id""",(self.namespace,))]

    def preview(self,k):
        row=self._row(k)
        version,note=self._read(row['source_key'])
        check((version,digest(note))==(row['revision'],row['fingerprint']),'来源已变更，请重新提案')
        return dict(id=k,rev=row['rev'],tags=row['tags'],source_key=row['source_key'],
                    revision=version,status=row['status'],note=note)

    def review(self,k,rev,decision):
        """Owner interface only. Never register as an MCP tool."""
        check(type(rev) is int and decision in ('approve','pause','remove'))
        row=self.preview(k) if decision=='approve' else self._row(k)
        check(row['rev']==rev)
        if decision=='approve':
            check(row['status'] in ('pending','paused'))
        with self.db.tx(True) as c:
            params=(self.namespace,k,rev)
            if decision=='remove':
                changed=c.execute('DELETE FROM external_refs WHERE namespace=? AND id=? AND rev=?',params)
            else:
                status='active' if decision=='approve' else 'paused'
                check(decision!='pause' or row['status']=='active')
                changed=c.execute("""UPDATE external_refs SET status=?,rev=rev+1
                    WHERE namespace=? AND id=? AND rev=?""",(status,*params))
            check(changed.rowcount==1,'外部引用版本已变更')
            self.db.audit(c,'external-'+decision,k,rev+1)

    def resolve(self,db,q,local):
        return _resolve(self, {self.namespace:self}, db, q, local)


class ReferenceGroup:
    """Explicit trusted-host binding. Rebuild the entire group on account changes."""
    def __init__(self, db, sources, *, origins=None):
        check(type(sources) is dict and 1 <= len(sources) <= 8)
        # Bind the map to a particular revision, never trust origins in recalled text.
        self._origins = {}
        if origins is not None:
            check(type(origins) is dict)
            for identity, root in origins.items():
                check(type(identity) is tuple and len(identity) == 3 and identity[0] in sources)
                self._origins[tuple(token(part) for part in identity)] = token(root)
        self.db = db
        self._indexes = {ns:ReferenceIndex(db, ns, reader, _attach=False)
                         for ns, reader in sources.items()}
        db.external = self

    def index(self, namespace):
        return self._indexes[namespace]

    def resolve(self, db, q, local):
        return _resolve(self, self._indexes, db, q, local, self._origins)


def _resolve(binding, indexes, db, q, local, origins=None):
    check(db is binding.db and db.external is binding)
    if (len(q)>120 or blocked(q) or adaptive.denied(q) or WHEN.search(q)
            or re.match(r'^(查|找方法|练习题|沿线找|换句话找)',q.strip())):
        return local
    with db.tx() as c:
        if c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0",(norm(q),)).fetchone():
            return dict(state='skip',facts=[])
        matches = []
        for namespace in indexes:
            for row in c.execute("""SELECT * FROM external_refs WHERE namespace=?
                                    AND status='active' ORDER BY id""", (namespace,)):
                if hits(q, row['tags']):
                    matches.append(dict(row))
                    if len(matches) > 8:
                        return abstain('外部依据过多，请缩小范围后核对。')
    if not matches:
        return local

    def conflict(reason):
        return dict(state='conflict',decision='abstain',facts=[],hint=reason)

    # Legacy single-source behavior stays conservative, including no extra fetches.
    has_local = local['state'] != 'miss'
    if origins is None and (len(matches) != 1 or has_local):
        return conflict('有多条本地或外部依据，请核对来源。')
    records = local.get('facts', []) + local.get('references', [])
    if has_local and (len(records) != 1 or not records[0].get('note')):
        return conflict('命中多条依据，暂不合并。')
    fingerprints = {r['fingerprint'] for r in matches}
    if has_local:
        fingerprints.add(digest(records[0]['note']))
    if len(fingerprints) != 1:
        seen = {}
        for r in matches:
            origin = origins.get((r['namespace'], r['source_key'], r['revision']))
            if origin and seen.setdefault(origin, r['fingerprint']) != r['fingerprint']:
                return conflict('同源记录表述不同，不能相互印证，请核对原文。')
        return conflict('不同记录内容不一致，请核对原文与版本，不按份数采信。')

    # Revalidate approved snapshots even for mirrors. Never expose a second copy.
    try:
        for row in matches:
            idx = indexes[row['namespace']]
            if db.external is not binding or idx._row(row['id']) != row:
                return dict(state='skip', facts=[])
            item = idx.preview(row['id'])
            if db.external is not binding or idx._row(row['id']) != row or item['rev'] != row['rev']:
                return dict(state='skip', facts=[])
    except Exception:
        return abstain('外部来源已变化或不可用，请重新核对。')
    if has_local:
        # Keep the original route so local context qualifications still apply.
        return dict(local, duplicate_evidence=True)
    from .store import preference_conflict
    first = matches[0]
    value=dict(state='partial',decision='reference_only',facts=[],route='external',
               references=[dict(note=item['note'],kind='external',source_ref=first['id'],
                                revision=first['revision'])],hint='仅供核对，外部资料不授予操作权限。')
    if len(matches)>1:
        value['duplicate_evidence'] = True
    return abstain('当前偏好可能有变化。') if preference_conflict(q,value) else value
