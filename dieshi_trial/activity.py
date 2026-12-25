"""Optional trusted-host activity log. No network, scheduler, tools or card writes."""
import hashlib
import json
import re
from datetime import datetime, timedelta
from .logic import BJ, blocked, check, norm, tag_keys, validate
from . import adaptive, followup
from .transition import threshold


def _key(value):
    check(type(value) is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,79}', value))
    return validate(value, 80)


def _now():
    return datetime.now(BJ)


def _event(c, key):
    row = c.execute("SELECT * FROM activity WHERE event=?", (_key(key),)).fetchone()
    check(row, '未知活动')
    return row


class ActivityPort:
    """One trusted host / one agent per private pilot. Construction opts in."""
    def __init__(self, db, agent, *, quiet=(22, 8), daily=1, cues=None, cooldown=7, concepts=None):
        check(db.scope == 'private' and db.owner == 'offline-pilot')
        check(type(daily) is int and 0 <= daily <= 100)
        check(type(quiet) is tuple and len(quiet) == 2 and
              all(type(h) is int and 0 <= h < 24 for h in quiet))
        check(type(cooldown) is int and 1 <= cooldown <= 365)
        from .concepts import Concepts
        self.concepts = Concepts(concepts) if concepts else None
        self.cooldown = cooldown
        self.cues = {}
        for (peer, topic), (card, rev, words) in (cues or {}).items():
            check(all(type(x) is int and 0 < x < 2**62 for x in (card, rev)))
            check(type(words) is tuple and 1 <= len(words) <= 12)
            labels = tuple(sorted({norm(validate(w, 30)) for w in words}))
            check(all(len(w) >= 2 and not blocked(w) for w in labels))
            self.cues[_key(peer), _key(topic)] = (card, rev, labels)
        self.db = db
        self.agent = _key(agent)
        self.quiet, self.daily = quiet, daily
        with db.tx(True) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS activity_owner(
                         id INTEGER PRIMARY KEY CHECK(id=1), agent TEXT NOT NULL)""")
            c.execute("INSERT OR IGNORE INTO activity_owner VALUES(1,?)", (agent,))
            self._bound(c)
            c.execute("""CREATE TABLE IF NOT EXISTS activity(
                event TEXT PRIMARY KEY, peer TEXT NOT NULL, topic TEXT NOT NULL,
                action TEXT NOT NULL, planned TEXT NOT NULL, state TEXT NOT NULL,
                attempted TEXT, day TEXT, receipt TEXT UNIQUE, finished TEXT,
                card INTEGER, rev INTEGER, rule_stamp TEXT)""")
            # RC24 pilots keep their history. Old queued suggestions have no stamp.
            if 'rule_stamp' not in {r['name'] for r in c.execute("PRAGMA table_info(activity)")}:
                c.execute("ALTER TABLE activity ADD COLUMN rule_stamp TEXT")
            c.execute("CREATE INDEX IF NOT EXISTS activity_day ON activity(peer,action,day)")
            c.execute("CREATE INDEX IF NOT EXISTS activity_topic ON activity(peer,topic,state)")
            c.execute("""CREATE TABLE IF NOT EXISTS perspective(
                event TEXT NOT NULL, rev INTEGER NOT NULL, model TEXT NOT NULL,
                source TEXT NOT NULL, stage TEXT NOT NULL, note TEXT NOT NULL,
                reason TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(event,rev))""")

            c.execute("""CREATE TABLE IF NOT EXISTS cue_usage(
                seq INTEGER PRIMARY KEY, token TEXT NOT NULL UNIQUE, peer TEXT NOT NULL,
                topic TEXT NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL)""")
            c.execute("CREATE INDEX IF NOT EXISTS usage_topic ON cue_usage(peer,topic,seq)")

    def record_use(self, key, peer, topic, kind):
        """Trusted host acknowledgements, one opaque key per occurrence.

        'mentioned' requires the host's actual passive delivery receipt.
        Proactive deliveries are counted from outcome(), never logged twice.
        """
        check(kind in ('recalled','mentioned','mute','resume'))
        args=(_key(key),_key(peer),_key(topic),kind)
        with self.db.tx(True) as c:
            self._bound(c)
            check(not c.execute('SELECT 1 FROM activity WHERE receipt=?',(key,)).fetchone())
            existing=c.execute('SELECT peer,topic,kind FROM cue_usage WHERE token=?',(key,)).fetchone()
            if existing:
                check(tuple(existing)==args[1:],'使用记录编号已占用')
                return 'unchanged'
            c.execute('INSERT INTO cue_usage(token,peer,topic,kind,at) VALUES(?,?,?,?,?)',
                      (*args,_now().isoformat()))
            if kind=='resume':
                # Plain greetings queued before or during mute also need fresh plans.
                c.execute("""UPDATE activity SET state='stale' WHERE peer=? AND topic=?
                           AND action='message' AND state='planned'""",(peer,topic))
            return 'recorded'

    def _usage(self,c,peer,topic,now):
        row=c.execute("""SELECT seq,kind FROM cue_usage WHERE peer=? AND topic=?
            AND kind IN ('mute','resume') ORDER BY seq DESC LIMIT 1""",(peer,topic)).fetchone()
        since=(now-timedelta(days=self.cooldown)).isoformat()
        counts=dict(c.execute("""SELECT kind,count(*) FROM cue_usage WHERE peer=? AND topic=?
                    AND at>? AND kind IN ('recalled','mentioned') GROUP BY kind""",(peer,topic,since)))
        sent=c.execute("""SELECT count(*) FROM activity WHERE peer=? AND topic=? AND action='message'
                          AND state='confirmed' AND finished>?""",(peer,topic,since)).fetchone()[0]
        return dict(muted=bool(row and row['kind']=='mute'),revision=row['seq'] if row else 0,
                    recalled=counts.get('recalled',0),mentioned=counts.get('mentioned',0)+sent)

    def usage(self,peer,topic):
        with self.db.tx() as c:
            self._bound(c)
            return self._usage(c,_key(peer),_key(topic),_now())

    def _bound(self, c):
        row = c.execute("SELECT agent FROM activity_owner WHERE id=1").fetchone()
        check(row and row[0] == self.agent, '活动库归属不符')

    def wake(self, topic, *, peer='', query=None):
        """Read a short cue once, without simulating a user or granting a send."""
        _key(topic)
        if peer != '':
            _key(peer)
        with self.db.tx() as c:
            self._bound(c)
            select = """SELECT event,action,state,planned,attempted,finished
                        FROM activity WHERE topic=? AND peer=? """
            args = (topic, peer)
            rows = c.execute(select + "ORDER BY rowid DESC LIMIT 5", args)
            result = dict(recent=[dict(row) for row in rows], decision='reference_only')
            # Bounded reconciliation independent of how many plans were skipped.
            for field, clause in (
                ('unresolved', "state IN ('attempted','unknown') ORDER BY attempted DESC"),
                ('latest_result', "state IN ('confirmed','failed') ORDER BY finished DESC,rowid DESC"),
            ):
                row = c.execute(select + "AND " + clause + " LIMIT 1", args).fetchone()
                result[field] = dict(row) if row else None
        if query is not None:
            result['memory'] = self.db.recall(validate(query, 120))
        return result

    def _stamp(self, c, peer, topic):
        # No message content, even hashed. A new veto anywhere in this pilot
        # invalidates all older suggestions. This is freshness, not authority.
        veto = c.execute("SELECT max(seq) FROM log WHERE verb='veto' OR verb LIKE 'ledger-%'").fetchone()[0]
        rules = sorted((t, spec) for (p, t), spec in self.cues.items() if p == peer)
        parts = [self.agent, peer, topic, rules, veto, self._usage(c,peer,topic,_now())['revision']]
        if self.concepts:
            parts.append(self.concepts.groups)
        payload = json.dumps(parts, separators=(',', ':'))
        return hashlib.sha256(payload.encode()).hexdigest()

    def _association(self, c, peer, topic, now):
        spec = self.cues.get((peer, topic))
        if not spec:
            return 'disabled', None
        card, rev, _ = spec
        row = c.execute("""SELECT * FROM cards WHERE id=? AND rev=? AND status='active'
            AND lane='daily' AND who='us' AND kind='owner' AND topic='custom'
            AND parent IS NULL AND on_day=''""", (card, rev)).fetchone()
        from .context import cue_allowed
        if not row or blocked(row['note']) or not cue_allowed(c,card,rev):
            return 'unavailable', None
        from dieshi_core.ledger import filter_old
        if filter_old(c, row['tags'], {'facts':[dict(row)]}).get('decision') == 'abstain':
            return 'unavailable', None
        # A standalone suggestion must not split a longer account.
        if followup.touches(c, card) or c.execute(
                "SELECT 1 FROM links WHERE src=? OR dest=?", (card, card)).fetchone():
            return 'context_required', None
        keys = set(tag_keys(row['tags']))
        for other in c.execute("""SELECT tags FROM cards WHERE status='active' AND id<>?
                AND lane='daily' AND (on_day='' OR on_day=?)""", (card, now.date().isoformat())):
            if keys.intersection(tag_keys(other[0])):
                return 'ambiguous', None
        if self._usage(c,peer,topic,now)['mentioned']:
            return 'cooldown', None
        # Three recent mentions earn a second cooldown interval. Pure
        # retrieval and unknown/failed delivery never inflate this count.
        horizon=(now-timedelta(days=self.cooldown*2)).isoformat()
        recent=c.execute("""SELECT count(*) FROM (
            SELECT at FROM cue_usage WHERE peer=? AND topic=? AND kind='mentioned' AND at>?
            UNION ALL SELECT finished FROM activity WHERE peer=? AND topic=? AND action='message'
            AND state='confirmed' AND finished>?)""",(peer,topic,horizon,peer,topic,horizon)).fetchone()[0]
        if recent>=3:
            return 'repeated', None
        since = (now - timedelta(days=self.cooldown)).isoformat()
        if c.execute("""SELECT 1 FROM activity WHERE peer=? AND card=? AND
                        (state IN ('attempted','unknown') OR
                        (state='confirmed' AND finished>?)) LIMIT 1""", (peer, card, since)).fetchone():
            return 'cooldown', None
        return 'cue', row

    def suggest(self, peer, text, *, permitted):
        """One curated, optional shared anecdote. Neither a lookup nor a mention writes here."""
        check(type(permitted) is bool)
        _key(peer)
        if not permitted:
            return dict(reason='denied')
        if type(text) is not str or len(text) > 300 or not text.strip():
            return dict(reason='skip')
        # Conservative for unsolicited associations, regardless of cue vocabulary.
        # Mask only lexical exceptions, keeping any separate negation intact.
        from .logic import misplaced
        guard = re.sub(r'特别|不管怎样|没关系|无聊', '。', text)
        if (not text.isprintable()
                or blocked(text) or misplaced(text) or adaptive.denied(text) or threshold(text, 'chat') is None
                or re.search(r'不|没|未|无|勿|别|莫|并非|难道|似乎|可能|也许|要是|会否|[?？]', guard)):
            return dict(reason='skip')
        cue = norm(validate(text, 300))
        hits = [t for (p, t), (_, _, labels) in self.cues.items()
                if peer == p and any(w in cue for w in labels)]
        if self.concepts:
            for (p,t),(_,_,labels) in self.cues.items():
                if p==peer and t not in hits and any(self.concepts.equivalent_span(cue,w) for w in labels):
                    hits.append(t)
        if len(hits) != 1:
            return dict(reason='ambiguous' if hits else 'miss')
        topic = hits[0]
        with self.db.tx() as c:
            self._bound(c)
            now = _now()
            hold = self._hold(c, dict(peer=peer, topic=topic), now)
            if hold:
                return dict(reason=hold)
            if c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0", (cue,)).fetchone():
                return dict(reason='veto')
            reason, row = self._association(c, peer, topic, now)
            if row is None:
                return dict(reason=reason)
            return dict(reason=reason, topic=topic,
                        reference=(row['id'], row['rev'], self._stamp(c, peer, topic)),
                        note=row['note'], decision='reference_only')

    def plan(self, event, topic, *, action, peer='', reference=None):
        _key(topic)
        check(action in ('message', 'read', 'write', 'visit'))
        if action == 'message':
            _key(peer)
        else:
            check(peer == '')
        card = rev = stamp = None
        if reference is not None:
            check(action == 'message' and type(reference) is tuple and len(reference) in (2, 3))
            card, rev = reference[:2]
            if len(reference) == 3:
                stamp = reference[2]
                check(type(stamp) is str and re.fullmatch('[0-9a-f]{64}', stamp))
            check(type(card) is type(rev) is int and
                  self.cues.get((peer, topic), ())[:2] == (card, rev))
        if action == 'message' and reference is None and (peer, topic) in self.cues:
            # Keep an idempotent audit row even if a host drops the reference.
            # A later config change must never promote this to a plain message.
            stamp = 'missing-reference'
        args = (_key(event), peer, topic, action, card, rev, stamp)
        with self.db.tx(True) as c:
            self._bound(c)
            c.execute("""INSERT OR IGNORE INTO activity(event,peer,topic,action,card,rev,rule_stamp,planned,state)
                         VALUES(?,?,?,?,?,?,?,?,'planned')""", (*args, _now().isoformat()))
            r = _event(c, event)
            stored = (r['peer'], r['topic'], r['action'], r['card'], r['rev'], r['rule_stamp'])
            check(stored == args[1:], '活动编号已占用')
            return r['state']

    def _hold(self, c, r, now):
        if self._usage(c,r['peer'],r['topic'],now)['muted']:
            return 'muted'
        start, end = self.quiet
        if (now.hour - start) % 24 < (end - start) % 24:
            return 'quiet'
        day = now.date().isoformat()
        args = (r['peer'], r['topic'], day)
        if c.execute("""SELECT 1 FROM activity WHERE peer=? AND topic=? AND action='message'
                        AND (day=? OR state IN ('attempted','unknown') OR
                             (state='confirmed' AND substr(finished,1,10)=?)) LIMIT 1""",
                     (*args, day)).fetchone():
            return 'duplicate'
        used = c.execute("""SELECT count(*) FROM activity WHERE action='message' AND peer=?
                         AND (day=? OR (state='confirmed' AND substr(finished,1,10)=?))""",
                         (r['peer'], day, day)).fetchone()[0]
        if used >= self.daily:
            return 'limit'

    def attempt(self, event, *, permitted):
        """Only a fresh reservation may proceed. Host supplies current permission."""
        check(type(permitted) is bool)
        with self.db.tx(True) as c:
            self._bound(c)
            r = _event(c, event)
            if not permitted:
                return 'denied'
            if r['state'] == 'stale':
                return 'stale'
            if r['state'] != 'planned':
                return 'duplicate'
            now = _now()
            if r['action'] == 'message':
                hold = self._hold(c, r, now)
                if hold:
                    return hold
                if r['card'] is None and (r['rule_stamp'] == 'missing-reference'
                        or (r['peer'],r['topic']) in self.cues):
                    c.execute("UPDATE activity SET state='stale' WHERE event=?", (event,))
                    return 'reference_required'
                if r['card'] is not None:
                    reason, row = self._association(c, r['peer'], r['topic'], now)
                    if row is None:
                        return reason
                    if (row['id'], row['rev']) != (r['card'], r['rev']):
                        return 'unavailable'
                    if r['rule_stamp'] != self._stamp(c, r['peer'], r['topic']):
                        # A rejected plan must not revive if old settings return.
                        c.execute("UPDATE activity SET state='stale' WHERE event=?", (event,))
                        return 'stale'
            c.execute("UPDATE activity SET state='attempted',attempted=?,day=? WHERE event=?",
                      (now.isoformat(), now.date().isoformat(), event))
            return 'reserved'

    def outcome(self, event, state, *, receipt=None):
        """Trusted adapter only. Timeouts stay unresolved until host reconciliation."""
        check(state in ('unknown', 'confirmed', 'failed'))
        if state == 'unknown':
            check(receipt is None)
        else:
            _key(receipt)
        with self.db.tx(True) as c:
            self._bound(c)
            r = _event(c, event)
            if r['state'] == state and r['receipt'] == receipt:
                return state
            check(r['state'] in ('attempted', 'unknown'), '没有对应尝试或已有最终回执')
            if receipt:
                check(not c.execute('SELECT 1 FROM cue_usage WHERE token=?',(receipt,)).fetchone())
                check(not c.execute("SELECT 1 FROM activity WHERE receipt=?", (receipt,)).fetchone(),
                      '回执已被使用')
            c.execute("UPDATE activity SET state=?,receipt=?,finished=? WHERE event=?",
                      (state, receipt, _now().isoformat() if receipt else None, event))
            return state

    def reflect(self, event, note, *, model, source, stage, previous=0, reason=''):
        """A short authored note, never a trace, command, identity or verified fact."""
        check(source in ('self', 'inspired', 'mixed', 'unsure'))
        check(stage in ('tentative', 'considered', 'unresolved', 'withdrawn'))
        check(type(previous) is int and 0 <= previous < 2**62)
        if previous:
            reason = validate(reason, 120)
        else:
            check(reason == '' and stage != 'withdrawn')
        with self.db.tx(True) as c:
            self._bound(c)
            check(_event(c, event)['state'] == 'confirmed', '先核对经历回执')
            last = c.execute("SELECT max(rev) FROM perspective WHERE event=?", (event,)).fetchone()[0]
            check((last or 0) == previous, '看法已更新')
            c.execute("INSERT INTO perspective VALUES(?,?,?,?,?,?,?,?)",
                      (event, previous+1, _key(model), source, stage, validate(note, 180),
                       reason, _now().isoformat()))
            return previous+1

    def views(self, event, *, history=False):
        check(type(history) is bool)
        with self.db.tx() as c:
            self._bound(c)
            _event(c, event)
            rows = c.execute("""SELECT * FROM perspective WHERE event=?
                                ORDER BY rev DESC LIMIT ?""", (event, 30 if history else 1))
            return [dict(row, agent=self.agent, kind='agent_view', decision='reference_only')
                    for row in rows if history or row['stage'] != 'withdrawn']

    def continuity(self, topic, *, peer='', limit=3):
        """Read only confirmed experiences and their latest non-withdrawn view."""
        _key(topic)
        if peer:
            _key(peer)
        check(type(limit) is int and 1 <= limit <= 5)
        with self.db.tx() as c:
            self._bound(c)
            rows=c.execute("""SELECT a.event,a.action,a.finished,p.rev,p.model,p.source,
                      p.stage,p.note,p.reason,p.created
                FROM activity a LEFT JOIN perspective p ON p.event=a.event
                    AND p.rev=(SELECT max(rev) FROM perspective WHERE event=a.event)
                WHERE a.topic=? AND a.peer=? AND a.state='confirmed'
                ORDER BY a.finished DESC,a.rowid DESC LIMIT ?""",(topic,peer,limit))
            events=[]
            for row in rows:
                entry={k:row[k] for k in ('event','action','finished')}
                if row['rev'] and row['stage']!='withdrawn':
                    view={k:row[k] for k in ('rev','model','source','stage','note','reason','created')}
                    entry['view']=dict(view,kind='agent_view',decision='reference_only')
                events.append(entry)
        return dict(events=events,agent=self.agent,decision='reference_only',
                    hint='回执只证明动作结果。看法可修订，不是用户事实或行动授权。')
