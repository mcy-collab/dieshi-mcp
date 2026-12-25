"""A single, fixed MCP destination. A Stop is never a transcript or a new fact.

Host code supplies a previously authenticated call_tool(name, arguments).
No ambient credentials, dynamic destination, prompt, or conversation content.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

# Public package: an isolated fixture. No account, endpoint or production tool.
READ = "fixture_interaction_snapshot"
WRITE = "fixture_interaction_write"
TARGET = "示例状态"
KINDS = {
    "official.review": "核对了示例中的操作说明。",
    "official.exchange": "示例中结束了一轮交流。",
    "codex.stop": "示例中完成了一轮任务。",
    "dot.daily": "示例中的日常互动已结束。",
    "dot.work": "示例中的工作讨论已结束。",
    "dot.garden": "示例中的花园讨论已结束。",
}
KEY = re.compile(r"hw_[0-9a-f]{60}")
SOURCE = re.compile(r"[A-Za-z0-9_.:-]{1,128}")
MAX_AGE = 900
LEASE = 60


class Invalid(ValueError):
    """Fixed messages only. Do not copy upstream exceptions into logs."""


def require(value):
    if not value:
        raise Invalid("心潮事件或回执无效，未确认更新。")


def event_key(thread, turn):
    # Identical on every delivery path, including relay 0.2.1 and retries.
    require(all(type(s) is str and SOURCE.fullmatch(s) for s in (thread, turn)))
    raw = json.dumps(["heartwave-stop-v1", thread, turn], separators=(",", ":"))
    return "hw_" + hashlib.sha256(raw.encode()).hexdigest()[:60]


def binding(owner, instance):
    require(all(type(s) is str and SOURCE.fullmatch(s) for s in (owner, instance)))
    return hashlib.sha256(f"{owner}|{instance}|{TARGET}".encode()).hexdigest()


def unwrap(result):
    if type(result) is dict and "content" in result:
        require(result.get("isError", False) is False)
        content = result["content"]
        require(type(content) is list and len(content) == 1 and type(content[0]) is dict
                and content[0]["type"] == "text")
        result = content[0]["text"]
    if type(result) is str:
        require(len(result) <= 32768)
        result = json.loads(result)
    require(type(result) is dict and not result.get("error") and result.get("isError", False) is False)
    return result


def timestamp(raw):
    require(isinstance(raw, str) and len(raw) < 48)
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    require(dt.tzinfo is not None)
    return dt.timestamp()


def revision(n):
    require(type(n) is int and 0 <= n < 2**62)
    return n


@dataclass(frozen=True)
class Snapshot:
    revision: int
    conversation: float
    state: str

    @classmethod
    def read(cls, call):
        data = unwrap(call(READ, {}))
        require(data.get("agent") == TARGET)
        state = data["consciousness"]
        require(type(state) is str and re.fullmatch(r"[a-z_]{1,32}", state))
        when = data["lastConversationAt"]
        return cls(revision(data["revision"]), timestamp(when) if when is not None else 0, state)


class Outbox:
    """One private queue per trusted owner and installed extension generation.

    Retries are dispatched by the existing host. No worker, timer or hook is installed.
    Only event class, opaque keys, lease and receipt metadata reach disk.
    """
    def __init__(self, path, *, owner, instance, clock=time.time):
        p = Path(path)
        require(p.is_absolute() and p == p.resolve() and p.parent.is_dir())
        self.path, self.clock = p, clock
        self.key = binding(owner, instance)
        self._check(p.parent, True)
        if not p.exists():
            try:
                os.close(os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                pass
        self._check(p, False)
        with self.tx() as c:
            c.execute("CREATE TABLE IF NOT EXISTS target(binding TEXT NOT NULL)")
            r = c.execute("SELECT binding FROM target").fetchall()
            if not r:
                c.execute("INSERT INTO target VALUES(?)", (self.key,))
            else:
                require(len(r) == 1 and r[0][0] == self.key)
            c.execute("""CREATE TABLE IF NOT EXISTS deliveries(
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, created REAL NOT NULL,
                phase TEXT NOT NULL, due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                lease TEXT, expires REAL, pre INTEGER, previous REAL, post INTEGER,
                observed INTEGER, present INTEGER, outcome TEXT)""")

    @staticmethod
    def _check(p, directory):
        require(not p.is_symlink() and (p.is_dir() if directory else p.is_file()))
        st = p.stat()
        require(directory or st.st_nlink == 1)
        if os.name == "posix":
            require(st.st_uid == os.getuid() and st.st_mode & 0o077 == 0)

    @contextmanager
    def tx(self):
        self._check(self.path, False)
        c = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=3)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM sqlite_master WHERE name='target'").fetchone():
                r = c.execute("SELECT binding FROM target").fetchall()
                require(len(r) == 1 and r[0][0] == self.key)
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()

    def enqueue(self, key, kind, occurred_at):
        require(type(key) is str and KEY.fullmatch(key) and kind in KINDS)
        require(type(occurred_at) in (float, int))
        now = self.clock()
        with self.tx() as c:
            previous = c.execute("SELECT kind,phase FROM deliveries WHERE id=?", (key,)).fetchone()
            if previous:
                require(previous["kind"] == kind)
                return "duplicate"
            # Never turn an imported conversation, replay or old job into a fresh visit.
            require(-5 <= now - occurred_at <= MAX_AGE)
            c.execute("INSERT INTO deliveries(id,kind,created,phase,due) VALUES(?,?,?,'pending',?)",
                      (key, kind, occurred_at, now))
        return "queued"

    def get(self, key):
        with self.tx() as c:
            row = c.execute("""SELECT id,kind,phase,attempts,pre,post,observed,present,outcome
                               FROM deliveries WHERE id=?""", (key,)).fetchone()
        return dict(row) if row else None

    def _lease(self, key):
        now = self.clock()
        with self.tx() as c:
            row = c.execute("""SELECT * FROM deliveries WHERE id=? AND due<=?
                AND phase IN ('pending','verify') AND (lease IS NULL OR expires<=?)""",
                            (key, now, now)).fetchone()
            if not row:
                return None
            if row["attempts"] >= 6 or now - row["created"] > MAX_AGE:
                c.execute("UPDATE deliveries SET phase='review',outcome='expired' WHERE id=?", (key,))
                return None
            token = secrets.token_hex(16)
            c.execute("UPDATE deliveries SET lease=?,expires=?,attempts=attempts+1 WHERE id=?",
                      (token, now + LEASE, key))
            return dict(row, lease=token)

    def _update(self, row, **fields):
        now = self.clock()
        with self.tx() as c:
            clauses = ",".join(k + "=?" for k in fields)
            changed = c.execute("UPDATE deliveries SET "+clauses+" WHERE id=? AND lease=? AND expires>?",
                                (*fields.values(), row["id"], row["lease"], now))
            require(changed.rowcount == 1)

    def revoke(self):
        with self.tx() as c:
            c.execute("""UPDATE deliveries SET phase='revoked',lease=NULL,outcome='permission_changed'
                         WHERE phase IN ('pending','verify')""")

    def ready(self):
        now = self.clock()
        with self.tx() as c:
            return [r[0] for r in c.execute("""SELECT id FROM deliveries WHERE phase IN
               ('pending','verify') AND due<=? AND (lease IS NULL OR expires<=?)
               ORDER BY created LIMIT 32""", (now, now))]

    def deliver(self, key, call, allowed):
        row = self._lease(key)
        if not row:
            return self.get(key)

        def checked(tool, arguments):
            if allowed() is not True:
                raise PermissionError()
            self._update(row, expires=self.clock() + LEASE)
            return call(tool, arguments)

        try:
            if row["phase"] == "pending":
                before = Snapshot.read(checked)
                if row["pre"] is None:
                    self._update(row, pre=before.revision, previous=before.conversation)
                    row.update(pre=before.revision, previous=before.conversation)
                require(before.revision >= row["pre"])
                require(self.clock() - row["created"] <= MAX_AGE)
                raw = checked(WRITE, {"event_id": key, "text": KINDS[row["kind"]]})
                post, outcome = receipt(raw, key, row["pre"])
                self._update(row, phase="verify", post=post, outcome=outcome)
                row.update(phase="verify", post=post, outcome=outcome)
            after = Snapshot.read(checked)
            if after.revision < row["post"]:
                raise TimeoutError()
            if allowed() is not True:
                raise PermissionError()
            present = (after.conversation > row["previous"] and row["created"] - 5 <=
                       after.conversation <= self.clock() + 60)
            confirmed = present and row["outcome"] != "not_applied"
            self._update(row, phase="verified" if confirmed else "recorded", lease=None, observed=after.revision,
                         present=int(present))
        except PermissionError:
            self._end(row, "revoked", "permission_changed")
        except (Invalid, KeyError, TypeError, ValueError):
            self._end(row, "review", "invalid_receipt")
        except Exception:
            # Unknown write outcome is retried using the original id. If an ack was
            # recorded, phase='verify' ensures the only remaining call is a read.
            if row["attempts"] >= 5:
                self._end(row, "review", "attempts_exhausted")
            else:
                try:
                    self._update(row, lease=None, due=self.clock()+2**(row["attempts"]+1))
                except Invalid:
                    pass
        return self.get(key)

    def _end(self, row, phase, outcome):
        try:
            self._update(row, phase=phase, lease=None, outcome=outcome)
        except Invalid:
            pass


def receipt(raw, key, initial):
    from .receipts import check_write
    return check_write(unwrap(raw), key, initial)
