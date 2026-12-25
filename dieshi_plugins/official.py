"""Consent-bound interaction adapter. Never accepts raw text, a URL or another target."""
from .heartwave import Outbox, KEY, require
from dieshi_core.extensions import Manifest

HEARTWAVE = Manifest("dieshi.heartwave", "1.0.0", "心潮互动",
                     "仅发送固定的一句互动和去重编号。核对回执后读回状态。", "write", "private",
                     ("interaction.id.read","heartwave.fixture.write","heartwave.fixture.snapshot"),
                     "on-turn", ("phase","event","at"))


class Interaction:
    """One host session and one installation per queue. The host can restart
    with the same authorized binding. An explicit disable revokes outstanding work.
    """
    def __init__(self, queue, session, call, *, granted):
        require(isinstance(queue, Outbox) and callable(call) and callable(granted))
        self._queue, self._call, self._granted, self._session = queue, call, granted, session
        with queue.tx() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS arrivals(
                id TEXT PRIMARY KEY, created REAL NOT NULL, state TEXT NOT NULL)""")

    def revoke(self, session):
        if session is None or session == self._session:
            self._queue.revoke()
            with self._queue.tx() as c:
                c.execute("UPDATE arrivals SET state='cancelled' WHERE state='open'")

    def __call__(self, args, current):
        def valid():
            return current() and self._granted() is True
        key, op, at = args["event"], args["phase"], args["at"]
        require(type(key) is str and KEY.fullmatch(key) and type(at) in (float,int))
        require(op in ("begin","end","cancel","resume"))
        q = self._queue
        if not valid():
            self.revoke(None)
            return {"status":"denied"}
        if op == "resume":
            # Never create new work from a retry, even after a power failure.
            return self._send(key, valid) if q.get(key) else {"status":"absent"}
        with q.tx() as c:
            if op == "begin":
                require(-5 <= q.clock() - at <= 900)
                c.execute("DELETE FROM arrivals WHERE created<?", (q.clock()-900,))
                accepted = c.execute("INSERT OR IGNORE INTO arrivals VALUES(?,?,'open')",
                                     (key, at)).rowcount
                return {"status":"ready" if accepted else "duplicate"}
            if op == "cancel":
                c.execute("UPDATE arrivals SET state='cancelled' WHERE id=? AND state='open'", (key,))
                return {"status":"cancelled"}
            row = c.execute("SELECT * FROM arrivals WHERE id=?", (key,)).fetchone()
            if not row or row["state"] != "open":
                return {"status":"ignored"}
            require(row["created"] <= at + 5 and -5 <= q.clock() - at <= 60)
            if q.clock() - row["created"] > 900:
                c.execute("UPDATE arrivals SET state='expired' WHERE id=?", (key,))
                return {"status":"expired"}
            if not valid():
                return {"status":"denied"}
            # This transition and enqueue must be crash-atomic.
            c.execute("UPDATE arrivals SET state='closed' WHERE id=?", (key,))
            previous = c.execute("SELECT kind FROM deliveries WHERE id=?", (key,)).fetchone()
            if previous:
                require(previous[0] == "official.exchange")
                return {"status":"duplicate"}
            c.execute("""INSERT INTO deliveries(id,kind,created,phase,due)
                         VALUES(?,'official.exchange',?,'pending',?)""", (key, at, q.clock()))
        return self._send(key, valid)

    def _send(self, key, valid):
        result = self._queue.deliver(key, self._call, valid)
        return {"status":result["phase"], "revision":result["observed"],
                "conversation_advanced":result["present"], "attempts":result["attempts"]}
