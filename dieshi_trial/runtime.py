"""Opt-in request middleware for an authenticated, single-agent host."""
import time
from .activity import ActivityPort, _key
from .logic import check, blocked, misplaced, candidate
from .adaptive import denied
from .port import MemoryPort, ident
from .store import today


class Runtime:
    """No autonomous scheduler or transport. Inputs come from trusted callbacks."""
    def __init__(self, port, activity=None):
        check(isinstance(port, MemoryPort) and port.db.scope=='private'
              and port.db.owner=='offline-pilot')
        check(activity is None or
              (isinstance(activity, ActivityPort) and activity.db is port.db))
        self.port, self.activity = port, activity
        with port.db.tx(True) as c:
            c.execute("""CREATE TABLE IF NOT EXISTS inbound(
                key TEXT PRIMARY KEY, route TEXT NOT NULL, elapsed INTEGER)""")

    def request(self, messages, *, event, session_id, platform, other='empty', need=None):
        """Return a request-local slot. Never append to the transcript."""
        start = time.monotonic_ns()
        p = self.port
        def clear(reason):
            return dict(action='clear', block='', route=reason)
        if not p.matches(session_id,platform):
            return clear('binding')
        if (type(messages) is not list or not messages or type(messages[-1]) is not dict
                or messages[-1].get('role')!='user'):
            return clear('role')
        text = messages[-1].get('content')
        if not p._valid(text) or blocked(text) or denied(text) or misplaced(text):
            return clear('skip')
        if other!='empty' or (need is not None and type(need) is not bool):
            return clear('other')
        review = p.review_route(text)
        if review is False:
            return clear('skip')
        key = ident(p.key+_key(event))
        # At most once. A crashed turn must not silently replay raw input.
        with p.db.tx(True) as c:
            if not c.execute("INSERT OR IGNORE INTO inbound VALUES(?,'started',NULL)",(key,)).rowcount:
                return clear('duplicate')
        route='idle'
        packet=clear(route)
        capture=p.capture and len(text)<=500 and candidate(text,today()) and not p.db.protected(text)
        if need is False:
            if capture:
                route='capture'
                p.db.observe(text)
        elif capture or p.warm or p.student is not None or need is True or review or p.needed(text):
            route='turn'
            packet=p.turn(text)
        elapsed=(time.monotonic_ns()-start)//1000
        with p.db.tx(True) as c:
            c.execute('UPDATE inbound SET route=?,elapsed=? WHERE key=?',(route,elapsed,key))
        return dict(packet,route=route,elapsed_us=elapsed)

    def finish(self, *, event, session_id, platform, **counts):
        if not self.port.matches(session_id,platform):
            return
        with self.port.db.tx() as c:
            if not c.execute('SELECT 1 FROM inbound WHERE key=? AND elapsed IS NOT NULL',
                             (ident(self.port.key+_key(event)),)).fetchone():
                return
        return self.port.receipt(request_id=event,session_id=session_id,platform=platform,**counts)

    def maintenance(self):
        # Called by the trusted host's daily maintenance timer, never by a message.
        check(self.port.retention is not None)
        return self.port.retention.sweep(apply=True)

    def report(self):
        with self.port.db.tx() as c:
            summary=[dict(row) for row in c.execute("""SELECT route,count(*) AS calls,
                       round(avg(elapsed)) AS mean_us FROM inbound GROUP BY route""")]
        return dict(self.port.report(),routes=summary)

    def tick(self, event, peer, text, *, permitted, deliver):
        """Host supplies a fresh cue, permission predicate and trusted receipt adapter."""
        a=self.activity
        check(a is not None and callable(permitted) and callable(deliver))
        _key(event)
        _key(peer)
        if permitted(peer) is not True:
            return 'denied'
        suggestion=a.suggest(peer,text,permitted=True)
        if suggestion['reason']!='cue':
            return suggestion['reason']
        topic=suggestion['topic']
        a.plan(event,topic,peer=peer,action='message',reference=suggestion['reference'])
        status=a.attempt(event,permitted=permitted(peer) is True)
        if status!='reserved':
            return status
        try:
            state,receipt=deliver(peer,event,suggestion)
            return a.outcome(event,state,receipt=receipt)
        except Exception:
            # An uncertain delivery must not be retried as a new success.
            return a.outcome(event,'unknown')
