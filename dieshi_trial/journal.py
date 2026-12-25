"""Private, opt-in, revisioned interpretations of confirmed activity.

Trusted adapter only. No MCP endpoints, scheduler, model calls or user-card writes.
A receipt attests to an action, not to a model's account of what it means.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .activity import ActivityPort, _key, _event, _now
from .budget import deliver
from .logic import check, validate


def _scope(topic, peer):
    return (_key(topic), _key(peer) if peer != '' else '')


def _evidence(c, scope, event, rev):
    row = _event(c, event)
    if ((row['topic'],row['peer']) != scope or row['state'] != 'confirmed'
            or not row['receipt'] or not row['finished']):
        return None
    item = dict(event=event, action=row['action'], finished=row['finished'])
    if rev:
        view = c.execute("""SELECT rev,stage,model,source,note,reason FROM perspective
                            WHERE event=? ORDER BY rev DESC LIMIT 1""",(event,)).fetchone()
        if not view or view['rev'] != rev or view['stage']=='withdrawn':
            return None
        item['view'] = dict(view, kind='agent_view')
    return item


class Journal:
    """One scope per topic and peer. One entry can cite several events."""
    def __init__(self, port, *, enabled=False):
        check(enabled is True and isinstance(port,ActivityPort),'宿主未启用个人记录')
        self.port = port
        with port.db.tx(True) as c:
            port._bound(c)
            c.execute("""CREATE TABLE IF NOT EXISTS reflections(
                topic TEXT NOT NULL, peer TEXT NOT NULL, rev INTEGER NOT NULL,
                model TEXT NOT NULL, source TEXT NOT NULL, stage TEXT NOT NULL,
                note TEXT NOT NULL, reason TEXT NOT NULL, question TEXT NOT NULL,
                evidence TEXT NOT NULL, created TEXT NOT NULL,
                PRIMARY KEY(topic,peer,rev))""")

    def record(self, topic, note, *, model, source, stage, evidence,
               peer='', previous=0, reason='', question=''):
        """Evidence pairs bind an event to its exact view revision, or 0 for action only."""
        scope = _scope(topic,peer)
        check(type(previous) is int and 0<=previous<2**62)
        check(source in ('self','inspired','mixed','unsure'))
        check(stage in ('tentative','considered','unresolved','withdrawn'))
        check(type(evidence) in (list,tuple) and len(evidence)<=5)
        if stage=='withdrawn':
            check(previous and not evidence and note=='' and question=='')
        else:
            note=validate(note,240)
            check(evidence,'先提供已确认经历')
            if question!='':
                question=validate(question,120)
        if previous:
            reason=validate(reason,120)
        else:
            check(reason=='')
        with self.port.db.tx(True) as c:
            self.port._bound(c)
            latest=c.execute('SELECT max(rev) FROM reflections WHERE topic=? AND peer=?',
                             scope).fetchone()[0]
            check((latest or 0)==previous,'已有较新的看法，请重新核对')
            seen=set()
            for pair in evidence:
                check(type(pair) in (tuple,list) and len(pair)==2)
                event,rev=pair
                check(_key(event) not in seen and type(rev) is int and 0<=rev<2**62)
                check(_evidence(c,scope,event,rev),'经历未确认、范围不符或观点已变更')
                seen.add(event)
            c.execute('INSERT INTO reflections VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                      (*scope,previous+1,_key(model),source,stage,note,reason,question,
                       json.dumps(evidence),_now().isoformat()))
        return previous+1

    def withdraw(self, topic, *, previous, model, reason, peer=''):
        return self.record(topic,'',peer=peer,previous=previous,model=model,source='self',
                           stage='withdrawn',evidence=[],reason=reason)

    def retract_interpretation(self, topic, *, event, view_rev, journal_rev,
                               peer='', confirm=False):
        """Owner action targeting the displayed interpretation and its source.

        Do not infer this request from the conversation. The caller must clear
        the derived journal slot after commit. Audit history stays private.
        """
        scope = _scope(topic, peer)
        check(confirm is True and all(type(v) is int and 0 < v < 2**62
                                      for v in (view_rev, journal_rev)))
        with self.port.db.tx(True) as c:
            self.port._bound(c)
            row = c.execute("""SELECT rev,stage,evidence FROM reflections
                WHERE topic=? AND peer=? ORDER BY rev DESC LIMIT 1""", scope).fetchone()
            check(row and row['rev'] == journal_rev and row['stage'] != 'withdrawn',
                  '手记已变更，请重新核对')
            evidence = json.loads(row['evidence'])
            check([_key(event), view_rev] in evidence
                  and all(_evidence(c, scope, key, rev) for key, rev in evidence),
                  '手记依据已变化或不匹配，请重新核对')
            now = _now().isoformat()
            reason = '本人已撤回这项解释'
            c.execute("""INSERT INTO perspective
                (event,rev,model,source,stage,note,reason,created)
                VALUES(?,?,'owner','unsure','withdrawn','',?,?)""",
                (event, view_rev+1, reason, now))
            c.execute("""INSERT INTO reflections
                (topic,peer,rev,model,source,stage,note,reason,question,evidence,created)
                VALUES(?,?,?,'owner','unsure','withdrawn','',?,'','[]',?)""",
                (*scope, journal_rev+1, reason, now))
            self.port.db.audit(c, 'retract-interpretation', 0, journal_rev+1)
        return dict(action='clear', block='', view_rev=view_rev+1, journal_rev=journal_rev+1)

    def erase_notes(self, topic, *, peer='', previous, confirm=False):
        """Owner only. Remove text, retain revision barriers and delivery receipts."""
        check(confirm is True and type(previous) is int and previous>0)
        scope=_scope(topic,peer)
        with self.port.db.tx(True) as c:
            self.port._bound(c)
            latest=c.execute('SELECT max(rev) FROM reflections WHERE topic=? AND peer=?',
                             scope).fetchone()[0]
            check(latest==previous,'记录已有变化')
            c.execute("""UPDATE reflections SET note='',reason='',question='',evidence='[]',
                     stage='withdrawn' WHERE topic=? AND peer=?""",scope)
            c.execute("""UPDATE perspective SET note='',reason='',stage='withdrawn'
                     WHERE event IN (SELECT event FROM activity WHERE topic=? AND peer=?)""",scope)
            c.execute("""INSERT INTO reflections VALUES(?,?,?,'owner','unsure','withdrawn',
                         '','','','[]',?)""",(*scope,previous+1,_now().isoformat()))
            self.port.db.audit(c,'erase-private-notes',0,previous+1)
        return previous+1

    def share(self,topic,rev,*,peer='',allow):
        """Explicitly expose only the chosen current note, never its source texts."""
        scope=_scope(topic,peer)
        check(type(allow) is bool and type(rev) is int)
        with self.port.db.tx(True) as c:
            self.port._bound(c)
            c.execute("""CREATE TABLE IF NOT EXISTS shared_notes(
                      topic TEXT,peer TEXT,rev INTEGER,PRIMARY KEY(topic,peer))""")
            row=c.execute("""SELECT rev,stage FROM reflections WHERE topic=? AND peer=?
                             ORDER BY rev DESC LIMIT 1""",scope).fetchone()
            check(row and row['rev']==rev)
            if allow:
                check(row['stage']!='withdrawn')
                c.execute('INSERT OR REPLACE INTO shared_notes VALUES(?,?,?)',(*scope,rev))
            else:
                c.execute('DELETE FROM shared_notes WHERE topic=? AND peer=?',scope)
            self.port.db.audit(c,'share-note' if allow else 'hide-note',0,rev)

    def history(self, topic, *, peer='', limit=10):
        """Explicit private audit. Old notes never appear in the normal handoff."""
        check(type(limit) is int and 1<=limit<=30)
        with self.port.db.tx() as c:
            self.port._bound(c)
            rows=c.execute("""SELECT * FROM reflections WHERE topic=? AND peer=?
                              ORDER BY rev DESC LIMIT ?""",(*_scope(topic,peer),limit))
            return [dict(r,kind='agent_view',decision='reference_only',
                         evidence=json.loads(r['evidence'])) for r in rows]

    def snapshot(self, topic, *, peer=''):
        """Consistent read after a restart. Do not fall back to an earlier belief."""
        scope=_scope(topic,peer)
        with self.port.db.tx() as c:
            self.port._bound(c)
            if peer and self.port._usage(c,peer,topic,_now())['muted']:
                return dict(state='skip',reason='muted')
            row=c.execute("""SELECT * FROM reflections WHERE topic=? AND peer=?
                             ORDER BY rev DESC LIMIT 1""",scope).fetchone()
            if not row or row['stage']=='withdrawn':
                return dict(state='skip',reason='withdrawn' if row else 'empty')
            items=[]
            for event,rev in json.loads(row['evidence']):
                item=_evidence(c,scope,event,rev)
                if item is None:
                    return dict(state='weak',decision='abstain',reason='stale',
                                hint='依据有变化，请重新核对个人看法。')
                items.append(item)
            view={k:row[k] for k in ('rev','model','source','stage','note','reason','created')}
            from dieshi_core.ledger import allowed
            if not allowed(c, topic, json.dumps([view, items, row['question']], ensure_ascii=False)):
                return dict(state='weak',decision='abstain',reason='stale',
                            hint='依据有变化，请重新核对个人看法。')
            return dict(state='partial',decision='reference_only',agent=self.port.agent,
                        topic=topic,confirmed_actions=items,view=dict(view,kind='agent_view'),
                        open_question=row['question'],
                        hint='回执只确认动作。看法可修订，不可当作用户事实、固定人格或操作权限。')

    def handoff(self, topic, *, peer='', visible=None, limit=1600):
        """Dedicated, replaceable context slot. Never splice or truncate evidence."""
        return deliver(self.snapshot(topic,peer=peer),limit,visible)


def demo():
    from .store import Store, initialize
    with TemporaryDirectory() as d:
        root=Path(d)/'pilot'
        port=ActivityPort(initialize(root,owner='offline-pilot'),'demo')
        j=Journal(port,enabled=True)
        examples=(('first','热闹的一局很有趣','我可能喜欢竞争',''),
                  ('second','合作解谜也很开心','一起解题也很有趣，胜负未必重要','第二次没有排名，也想再玩'))
        evidence=[]
        windows=[]
        for i,(event,view,note,reason) in enumerate(examples):
            model=('alpha','beta')[i]
            port.plan(event,'games',action='visit')
            check(port.attempt(event,permitted=True)=='reserved')
            port.outcome(event,'confirmed',receipt='fixture-'+event)
            rev=port.reflect(event,view,model=model,source='self',stage='tentative')
            evidence.append((event,rev))
            j.record('games',note,model=model,source='self',stage='tentative',
                     evidence=evidence,previous=i,reason=reason,question='下一次换一组同伴还一样吗？')
            port=ActivityPort(Store(root),'demo')
            j=Journal(port,enabled=True)
            windows.append(j.snapshot('games'))
        j.withdraw('games',previous=2,model='beta',reason='先搁置')
        return dict(synthetic=True,model_calls=0,windows=windows,
                    after_withdrawal=j.handoff('games')['action'])
