"""One private host window. Keep no journal text between prepare and take."""
from threading import Lock
from .journal import Journal, _scope
from .logic import check


class JournalSlot:
    """Trusted adapter only. Host must serialize actual dispatch and owner edits.

    The opaque ticket is local to this instance. Never save a returned block
    to chat history. Once taken, a block belongs to the caller.
    """
    def __init__(self, journal):
        check(isinstance(journal, Journal))
        self._journal = journal
        self._lock = Lock()
        self._pending = None

    def clear(self):
        with self._lock:
            self._pending = None

    def prepare(self, topic, *, peer='', permitted=False):
        with self._lock:
            self._pending = None
            if permitted is not True:
                return None
            snap = self._journal.snapshot(topic, peer=peer)
            if snap.get('decision') != 'reference_only':
                return None
            ticket = object()
            self._pending = (ticket, _scope(topic, peer), snap['view']['rev'])
            return ticket

    def take(self, ticket, *, permitted=False, limit=1600):
        """One shot. A replacement, failed read, or withdrawal means clear."""
        with self._lock:
            pending, self._pending = self._pending, None
            empty = dict(action='clear', block='')
            if not pending or pending[0] is not ticket or permitted is not True:
                return empty
            from .budget import deliver
            _, (topic, peer), rev = pending
            snap = self._journal.snapshot(topic, peer=peer)
            if snap.get('view', {}).get('rev') != rev:
                return empty
            p = deliver(snap, limit)
            if p['limited']:
                return empty
            return dict(action=p['action'], block=p['block'])

    def retract(self, topic, *, event, view_rev, journal_rev, peer='', confirm=False):
        with self._lock:
            self._pending = None
            return self._journal.retract_interpretation(topic, event=event,
                view_rev=view_rev, journal_rev=journal_rev, peer=peer, confirm=confirm)
