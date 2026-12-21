"""Last gate shared by Store.recall, its host hooks and MCP. No write permission."""
from . import followup


def abstain(reason):
    return dict(state='weak',decision='abstain',facts=[],hint=reason)


def local_current(db, records):
    # Revalidate before presentation, including callbacks that may change the DB.
    with db.tx() as c:
        waiting = followup.waiting(c)
        for item in records:
            key = item.get('id')
            if key is None:
                # The work projection omits internal identifiers.
                if db.scope != 'work':
                    return False
                matches = c.execute("SELECT id FROM cards WHERE status='active' AND note=?",
                                    (item['note'],)).fetchall()
                if not matches or any(r[0] in waiting for r in matches):
                    return False
                continue
            row = c.execute("""SELECT a.rev,a.note,a.parent,a.parent_rev,b.rev AS current,b.status
                FROM cards a LEFT JOIN cards b ON a.parent=b.id
                WHERE a.id=? AND a.status='active'""",(key,)).fetchone()
            if (not row or key in waiting or row['parent'] in waiting
                    or row['note'] != item.get('note') or row['rev'] != item.get('rev')):
                return False
            if row['parent'] and (row['current'] != row['parent_rev'] or row['status'] != 'active'):
                return False
            support=list(item.get('support',()))
            if 'example_set' in item:
                support.append(dict(id=item['example_set'],rev=item['example_rev']))
            for ex in support:
                if not c.execute("""SELECT 1 FROM cards WHERE id=? AND rev=? AND parent=?
                        AND parent_rev=? AND kind='paraphrase' AND status='active'""",
                        (ex['id'],ex['rev'],key,row['rev'])).fetchone():
                    return False
        return True


def finalize(db, q, result, *, external):
    records = result.get('facts', []) + result.get('references', [])
    if records and not local_current(db,records):
        return followup.hold()
    if (external and db.external is not None and (result['state'] in ('miss','hit') or result.get('route')=='concepts'
            or any(r.get('via') in ('encoder','paired_spans') for r in records))
            and not result.get('tone') and result.get('decision') in (None,'reference_only')
            and not result.get('intent') and not result.get('calculation')):
        return db.external.resolve(db,q,result)
    return result
