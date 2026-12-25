"""Metadata-only reconciliation before any import. No file/database/network access.

All grants, archive lookups, prior ledger and deletion markers must come from
the trusted host, never from imported records. No chat, summary, legacy token,
or raw identifier appears in the count report. Not an import authorization.
"""
from collections import Counter
from dataclasses import dataclass,asdict
import re
from .ledger import opaque, hashed, packed, require

DIGEST=re.compile("[a-f0-9]{64}")


@dataclass(frozen=True)
class Record:
    system:str
    domain:str
    legacy_id:str
    client:str
    kind:str
    digest:str
    session:str=""
    message:str=""
    speaker:str=""
    source_digest:str=""
    deleted:bool=False

    def key(self):
        return hashed(packed([self.system,self.domain,self.legacy_id]))

    def checksum(self):
        return hashed(packed(asdict(self)))


@dataclass(frozen=True)
class Grant:
    destination:str
    share:bool=False
    raw_read:bool=False


def _trace(row,grant,read_evidence):
    # A pointer to a verified source does not make a summary a quotation.
    if not grant.raw_read or not (row.session and row.message and row.source_digest
                                  and row.speaker in ("user","assistant","other")):
        return "unavailable"
    if not DIGEST.fullmatch(row.source_digest):
        return "unverified"
    origin=(row.system,row.domain,row.session,row.message)
    if read_evidence(origin)!=(row.speaker,row.source_digest):
        return "unverified"
    if row.kind!="direct":
        return "derived_with_source"
    return "exact" if row.digest==row.source_digest else "unverified"


def reconcile(items,*,private_domains,grants,read_evidence,previous=None,tombstones=()):
    """Return sanitized counts plus an internal digest map for repeat rehearsal.

    The caller can't obtain any private text from this module. Plans are hints
    for an independent owner-reviewed batch, never a set of active memories.
    """
    domains=tuple(opaque(d) for d in private_domains)
    require(len(set(domains))==len(domains)==3 and not set(domains)&{"shared","unassigned"})
    require(type(grants) is dict and callable(read_evidence))
    old=dict(previous or {})
    blocked=set(tombstones)
    groups={}
    status=Counter(total=0,proposed=0,skipped=0,isolated=0,rejected=0)
    why=Counter()
    traces=Counter()
    destinations=Counter()
    proposed={}
    for row in items:
        status["total"]+=1
        try:
            require(type(row) is Record)
            require(type(row.deleted) is bool and row.kind in ("direct","summary","inference"))
            for val in (row.system,row.domain,row.client):
                opaque(val)
            for val in (row.session,row.message,row.speaker,row.legacy_id):
                require(type(val) is str)
                if val:opaque(val)
            require(type(row.source_digest) is str and type(row.digest) is str)
            if not row.deleted:
                require(DIGEST.fullmatch(row.digest))
        except (ValueError,TypeError):
            status["rejected"]+=1
            why["invalid"]+=1
            continue
        if not row.legacy_id:
            status["isolated"]+=1
            why["missing_id"]+=1
            continue
        groups.setdefault(row.key(),[]).append(row)
        if row.deleted:blocked.add(row.key())
    for key,rows in groups.items():
        n=len(rows)
        if key in blocked:
            status["skipped"]+=n
            why["deleted"]+=n
            continue
        row=rows[0]
        if (len({r.checksum() for r in rows})!=1 or
                (key in old and old[key]!=row.checksum())):
            status["isolated"]+=n
            why["key_conflict"]+=n
            continue
        grant=grants.get((row.system,row.domain,row.client))
        if (not isinstance(grant,Grant) or grant.destination!=row.domain or
                (row.domain not in domains and not (row.domain=="shared" and grant.share is True))
                or type(grant.raw_read) is not bool):
            status["isolated"]+=n
            why["no_safe_binding"]+=n
            continue
        dup=n-int(key not in old)
        status["skipped"]+=dup
        why["identical"]+=dup
        if key in old:continue
        proposed[key]=row.checksum()
        status["proposed"]+=1
        destinations[grant.destination]+=1
        traces[_trace(row,grant,read_evidence)]+=1
    require(status["total"]==sum(status[k] for k in ("proposed","skipped","isolated","rejected")))
    return dict(counts=dict(status),reasons=dict(why),provenance=dict(traces),
                domains=dict(destinations)),proposed,blocked
