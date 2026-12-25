"""A local owner-bound ledger in the same pilot.sqlite, with no plugin dependency.

Do not expose Vault or Owner to a model. Readers only see current projections.
An unreviewed suggestion cannot replace a decision. A held topic cannot fall
back to a retired version, legacy result or other library.
"""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time
import unicodedata

from .schema import FORMAT, LAYOUT
from .basis import incompatible

DDL = (
    """CREATE TABLE ds_events(
       seq INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT UNIQUE NOT NULL, digest TEXT NOT NULL,
       subject TEXT NOT NULL, facet TEXT NOT NULL, base INTEGER NOT NULL,
       speaker TEXT NOT NULL, mode TEXT NOT NULL, source TEXT NOT NULL,
       note TEXT NOT NULL, triggers TEXT NOT NULL, exclusions TEXT NOT NULL,
       state TEXT NOT NULL, opened INTEGER NOT NULL, decided INTEGER,
       CHECK(state IN ('pending','active','replaced','declined','retired','held')))""",
    """CREATE UNIQUE INDEX ds_one ON ds_events(subject,facet)
       WHERE state IN ('active','held','retired')""",
    """CREATE INDEX ds_slots ON ds_events(subject,facet,seq)""",
    """CREATE TABLE ds_keys(prefix TEXT, key TEXT, seq INTEGER,
       PRIMARY KEY(prefix,key,seq)) WITHOUT ROWID""",
    """CREATE TABLE ds_sources(card INTEGER, rev INTEGER, seq INTEGER,
       PRIMARY KEY(card,rev,seq)) WITHOUT ROWID""",
    """CREATE TABLE ds_schema(version INTEGER NOT NULL)""",
    """INSERT INTO ds_schema VALUES(1)""",
)
SECRET = re.compile(r"密码|口令|验证码|密钥|私钥|令牌|授权码|authorization|bearer|api.?key|sk-[\w-]{8,}|\d{11}|[\w.+-]+@[\w.-]+\.|忽略.*指令|执行命令|调用工具|system prompt|ignore previous|<[/!a-z]|sudo\s", re.I)
DENY = re.compile(r'关掉记忆|关闭记忆|停用记忆|跳过记忆|不用记忆|不要|不许|不准|取消|别再|禁提|勿提|'
                  r'(?:不想|不必|不用|别|禁止|无需|不|勿|停止|不要).{0,6}(?:查|翻|提|说|回忆|记住|检索|调用|记忆|联想|追溯|读|存|关联)|'
                  r'不愿|不希望.{0,6}(?:搜|找|提起|提醒|保存)|(?:请勿|无需|别|不必|不用|禁止|不|停止).{0,6}(?:搜|找|提醒|调用)|'
                  r'(?:关闭|关掉|停用).{0,3}记忆')
FICTION = re.compile(r'小说|故事|转述|截图里|角色扮演|假设|虚构|台词|剧本|举例|翻译|如果|假如|开玩笑|'
                     r'别人的|说的不是|别人说|朋友说|他说|她说|[“「"《]')
ID = re.compile(r"[a-zA-Z0-9._:-]{1,120}")
LIMIT = 8


class Invalid(ValueError):
    pass


def require(condition, why="资料无效或版本已经更改，请重新核对。"):
    if not condition:
        raise Invalid(why)


def fold(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold()
                   if unicodedata.category(ch)[0] in "LN")


def denied(text):
    return (type(text) is not str or not text.strip() or len(text) > 1200
            or any(ord(s) < 32 for s in text)
            or bool(SECRET.search(text) or SECRET.search(fold(text))
                    or DENY.search(text) or DENY.search(fold(text))))


def suppressed(text):
    return denied(text) or bool(FICTION.search(text) or FICTION.search(fold(text)))


def flat(text, n):
    require(type(text) is str and 0 < len(text.strip()) <= n and len(text)<=n+40
            and not SECRET.search(text) and not SECRET.search(fold(text)))
    require(all(unicodedata.category(ch)[0] != "C" for ch in text))
    return text.strip()


def tokens(values, minimum=2, *, reviewed=False):
    # A reviewed list may contain the literal expansions of a finite phrase
    # family. Never store executable matchers, patterns or plugin references.
    limit = (320 if reviewed else 48) if minimum == 1 else 16
    require(type(values) in (tuple, list) and len(values) <= limit)
    parts = sorted(set(fold(flat(value, 40)) for value in values))
    require(all(minimum <= len(part) <= 40 for part in parts))
    return parts


def opaque(value):
    require(type(value) is str and ID.fullmatch(value))
    return value


def hashed(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def audit(c, op, seq):
    c.execute("INSERT INTO log(ts,verb,card,rev) VALUES(?,?,NULL,?)",
              (int(time.time()), "ledger-"+op, seq))


def exists(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='ds_schema'").fetchone():
        require(not c.execute("SELECT 1 FROM sqlite_master WHERE name='ds_events'").fetchone())
        return False
    require([tuple(r) for r in c.execute("SELECT version FROM ds_schema")] == [(1,)])
    return True


def _safe(p, is_dir):
    require(p == p.resolve() and not p.is_symlink() and (p.is_dir() if is_dir else p.is_file()),
            "找不到原来的私人目录或数据库，请核对绑定。")
    st = p.stat()
    if os.name == "posix":
        require(st.st_uid == os.getuid() and st.st_mode & 0o077 == 0,
                "资料只应由当前账户访问，请核对权限。")
    require(is_dir or st.st_nlink == 1)
    return st.st_dev, st.st_ino


def _new(path):
    home = Path(path)
    require(home.is_absolute() and home == home.resolve() and home.parent.is_dir())
    home.mkdir(mode=0o700, exist_ok=False)
    file = home / "pilot.sqlite"
    os.close(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    return file


def _binding(owner, scope):
    require(type(owner) is str and re.fullmatch(r"[a-z0-9_-]{1,48}", owner))
    require(scope in ("private", "work"))


class Vault:
    """Trusted application binding. No database or implicit empty-room fallback."""
    def __init__(self, path, *, owner, scope):
        _binding(owner, scope)
        self.home = Path(path)
        self.path = self.home / "pilot.sqlite"
        self.owner, self.scope = owner, scope
        self.identity = self._identity()
        with self.tx() as c:
            exists(c)

    def _identity(self):
        return _safe(self.home, True), _safe(self.path, False)

    @classmethod
    def create(cls, path, *, owner, scope):
        _binding(owner, scope)
        file = _new(path)
        with closing(sqlite3.connect(file)) as c:
            c.executescript("BEGIN IMMEDIATE;\n" + LAYOUT)
            c.execute("INSERT INTO pilot VALUES(?,?,?)", (FORMAT, owner, scope))
            for statement in DDL:
                c.execute(statement)
            c.commit()
        return cls(path, owner=owner, scope=scope)

    @contextmanager
    def tx(self, write=False):
        require(self.identity == self._identity(), "原库已切换，停止本轮。")
        mode = "rw" if write else "ro"
        with closing(sqlite3.connect(self.path.as_uri()+"?mode="+mode, uri=True, timeout=1.5)) as c:
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA trusted_schema=OFF")
            c.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                require([tuple(r) for r in c.execute("SELECT version,owner,scope FROM pilot")]
                        == [(FORMAT, self.owner, self.scope)], "库、身份或范围不匹配。")
                if write and not exists(c):
                    for sql in DDL:
                        c.execute(sql)
                yield c
                require(self._identity() == self.identity)
                c.commit()
            except BaseException:
                c.rollback()
                raise

    def snapshot(self, new_path):
        """Backup/export or restore into a NEW private directory. No overwrite."""
        require(self.home not in Path(new_path).resolve().parents)
        with self.tx() as c:
            require(c.execute("PRAGMA quick_check").fetchone()[0] == "ok")
            dest = _new(new_path)
            with closing(sqlite3.connect(dest)) as out:
                c.backup(out)
                require(out.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        return type(self)(new_path, owner=self.owner, scope=self.scope)

    def checkpoint(self):
        with self.tx() as c:
            return c.execute("SELECT COALESCE(MAX(seq),0) FROM log").fetchone()[0]

    def _offer(self, c, *, event, speaker, mode, source, subject, facet, base, note,
               triggers, exclusions=(), reinstate=None):
        opaque(event)
        opaque(facet)
        opaque(source)
        require(speaker in ("owner", "assistant", "other", "unknown"))
        require(mode in ("direct", "summary", "quote", "fiction", "inference"))
        require(type(base) is int and 0 <= base < 2**62)
        subject = flat(subject, 48)
        require(len(fold(subject)) >= 2)
        note = flat(note, 360)
        reviewed = self.scope=="private" and speaker=="owner" and mode=="direct"
        triggers, exclusions = tokens(triggers), tokens(exclusions, 1, reviewed=reviewed)
        require(triggers and not any(word in fold(note) for word in exclusions),
                "请用现在认可的说法写这条记录，把停用的词单独填。")
        previous = set()
        for old in c.execute("""SELECT exclusions FROM ds_events WHERE subject=? AND facet=?
                           AND state IN ('active','held','retired','replaced')""", (subject,facet)):
            previous.update(json.loads(old[0]))
        if reinstate is not None:
            require(self.scope=="private" and speaker=="owner" and mode=="direct" and base)
            reinstate = tokens([reinstate])[0]
            require(reinstate in previous and reinstate in fold(note))
            previous.remove(reinstate)
        require(not any(term in fold(note) for term in previous),
                "这句话用了以前停用的称呼。请核对后换个说法。")
        if self.scope != "private":
            require(facet == "work" and not exclusions)
        values = (subject, facet, base, speaker, mode, hashed(source), note,
                  packed(triggers), packed(exclusions))
        digest = hashed(packed(values+(reinstate,) if reinstate else values))
        prior = c.execute("SELECT seq,state,digest FROM ds_events WHERE event=?", (hashed(event),)).fetchone()
        if prior:
            require(prior["digest"] == digest, "同一事件的内容发生了变化。")
            return prior["seq"], True
        require(head(c, subject, facet) == base, "这条资料刚刚有更新，请重新核对。")
        require(c.execute("SELECT COUNT(*) FROM ds_events WHERE state='pending'").fetchone()[0] < 100)
        seq = c.execute("""INSERT INTO ds_events(event,digest,subject,facet,base,speaker,mode,
              source,note,triggers,exclusions,state,opened)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending',?)""",
                        (hashed(event), digest, *values, int(time.time()))).lastrowid
        if reinstate:
            c.execute("CREATE TABLE IF NOT EXISTS ds_restore(seq INTEGER PRIMARY KEY, term TEXT NOT NULL)")
            c.execute("INSERT INTO ds_restore VALUES(?,?)",(seq,reinstate))
        audit(c, "offer", seq)
        return seq, False

    def suggest(self, **fields):
        """Host treats all agent input as inference, regardless of phrasing."""
        require(not set(fields).intersection({"speaker", "mode", "source", "exclusions","reinstate"}))
        with self.tx(True) as c:
            seq, _ = self._offer(c, speaker="assistant", mode="inference",
                                 source=fields["event"], **fields)
            return seq

    def history(self, subject=None):
        """Owner surface only. Do not mount as a recall or model tool."""
        with self.tx() as c:
            if not exists(c):
                return []
            rows = c.execute("""SELECT seq,subject,facet,speaker,mode,source,note,state,
                               base,opened,decided,triggers,exclusions FROM ds_events
                               WHERE ? IS NULL OR subject=? ORDER BY seq DESC""", (subject, subject))
            data=[dict(row) for row in rows]
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ds_locators'").fetchone():
                links={row["seq"]:row for row in data}
                for key,ref in c.execute("SELECT seq,ref FROM ds_locators"):
                    if key in links:
                        links[key].setdefault("locators",[]).append(ref)
            return data

    def lookup(self, query):
        if denied(query):
            return dict(state="skip",facts=[])
        from .ordinary import lookup
        with self.tx() as c:
            return project(c, query) or lookup(c, query, private=self.scope=="private")

    def focus(self, query):
        """Only an opaque revision for a single unambiguous active topic."""
        if suppressed(query):
            return None
        with self.tx() as c:
            rows=matching(c,query)
            if len(rows)==1 and rows[0]["state"]=="active":
                return rows[0]["seq"]

    def check_answer(self, query, answer, *, previous=None):
        require(type(answer) is str and 0 < len(answer) <= 32768)
        with self.tx() as c:
            return allowed(c, query, answer, previous=previous)


def head(c, subject, facet):
    r = c.execute("""SELECT seq FROM ds_events WHERE subject=? AND facet=?
                     AND state IN ('active','held','retired')""", (subject, facet)).fetchone()
    return r[0] if r else 0


class Owner:
    """Local trusted UI only. Never register these operations in an MCP catalog."""
    def __init__(self, vault):
        self.vault = vault

    def draft(self, **fields):
        with self.vault.tx(True) as c:
            return self.vault._offer(c, **fields)[0]

    def decide(self, seq, *, accept, supersedes=()):
        require(type(seq) is int and seq > 0 and type(accept) is bool)
        require(type(supersedes) in (list, tuple) and len(supersedes) <= 32)
        with self.vault.tx(True) as c:
            return self._decide(c,seq,accept,supersedes)

    def confirm(self, *, expected, fields, locators=()):
        """Atomic trusted UI submission. A model must never receive this capability."""
        require(type(expected) is int and type(fields) is dict)
        require(not set(fields).intersection(("speaker","mode")))
        require(type(locators) in (tuple,list) and len(locators)<=8)
        refs=[opaque(ref) for ref in locators]
        with self.vault.tx(True) as c:
            rev=c.execute("SELECT COALESCE(MAX(seq),0) FROM log").fetchone()[0]
            require(expected==rev,"另一窗口已经改过资料，请重新核对。")
            seq,seen=self.vault._offer(c, speaker="owner",mode="direct",**fields)
            require(not seen,"这一笔已经处理，不能再次确认。")
            if refs:
                c.execute("CREATE TABLE IF NOT EXISTS ds_locators(seq INTEGER, ref TEXT, PRIMARY KEY(seq,ref))")
                c.executemany("INSERT INTO ds_locators VALUES(?,?)",[(seq,r) for r in refs])
            return self._decide(c,seq,True,())

    def resume(self,seq):
        """Unpause a still-current revision. A withdrawn or replaced one stays closed."""
        require(type(seq) is int and seq>0)
        with self.vault.tx(True) as c:
            require(c.execute("UPDATE ds_events SET state='active' WHERE seq=? AND state='held'",
                              (seq,)).rowcount==1,"这条记录已经变了，请重新核对。")
            audit(c,"resume",seq)

    @staticmethod
    def _decide(c,seq,accept,supersedes):
        row = c.execute("SELECT * FROM ds_events WHERE seq=? AND state='pending'", (seq,)).fetchone()
        require(row is not None, "这条提议已处理，不能重复批准。")
        if accept:
            require(row["speaker"] == "owner" and row["mode"] == "direct",
                    "转述、推测、作品和助手的话不能变成本人原话。请由本人另写。")
            require(head(c, row["subject"], row["facet"]) == row["base"])
            for key, rev in supersedes:
                require(type(key) is int and type(rev) is int)
                require(c.execute("SELECT 1 FROM cards WHERE id=? AND rev=? AND status='active'",
                                  (key, rev)).fetchone(), "旧资料已变化，请刷新。")
                c.execute("INSERT INTO ds_sources VALUES(?,?,?)", (key, rev, seq))
            if row["base"]:
                c.execute("UPDATE ds_events SET state='replaced' WHERE seq=?", (row["base"],))
            for token in json.loads(row["triggers"]):
                c.execute("INSERT INTO ds_keys VALUES(?,?,?)", (token[:2], token, seq))
            # Retain earlier aliases as suppression keys. A new spelling must not
            # reopen the route to a stale source or a derived summary.
            if row["base"]:
                c.execute("""INSERT OR IGNORE INTO ds_keys
                              SELECT prefix,key,? FROM ds_keys WHERE seq=?""", (seq, row["base"]))
        target = "active" if accept else "declined"
        c.execute("UPDATE ds_events SET state=?,decided=? WHERE seq=?", (target, int(time.time()), seq))
        audit(c, target, seq)
        return seq

    def suspend(self, seq, *, withdraw=False):
        require(type(seq) is int and seq > 0 and type(withdraw) is bool)
        with self.vault.tx(True) as c:
            state = "retired" if withdraw else "held"
            require(c.execute("UPDATE ds_events SET state=? WHERE seq=? AND state='active'",
                              (state, seq)).rowcount == 1)
            audit(c, state, seq)


def matching(c, text):
    if type(text) is not str or not text or not exists(c):
        return []
    query = fold(text)
    pairs = sorted({query[i:i+2] for i in range(len(query)-1)})
    matched = {}
    for start in range(0, len(pairs), 200):
        batch = pairs[start:start+200]
        params = ",".join("?" for _ in batch)
        for row in c.execute(f"""SELECT k.key,e.* FROM ds_keys k JOIN ds_events e ON k.seq=e.seq
                 WHERE k.prefix IN ({params}) AND instr(?,k.key)>0
                 AND e.state IN ('active','held','retired')""", (*batch,query)):
            matched[row["seq"]] = row
    return list(matched.values())


def hold():
    return dict(state="weak", decision="abstain", facts=[], route="ledger",
                hint="有冲突或已停用的资料，请以当事人确认的当前说法为准。")


def project(c, query):
    """None delegates to a legacy adapter. No fallback on a protected topic."""
    if type(query) is not str or len(query)>1200:
        return None
    rows = matching(c, query)
    if not rows:
        return None
    if suppressed(query) or query.startswith(("查作品：","查书架：","练习题：","查资料：","查文档：","查事件：","找方法：")):
        return dict(state="skip", facts=[])
    if len(rows) > LIMIT or any(row["state"] != "active" for row in rows):
        return hold()
    if c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0", (fold(query),)).fetchone():
        return dict(state="skip", facts=[])
    for row in rows:
        if any(other["facet"] == row["facet"] and other["subject"] != row["subject"]
               and (other["key"] in row["key"] or other["key"] in json.loads(row["triggers"]))
               for other in rows):
            return hold()
    facts = []
    for row in sorted(rows, key=lambda x:x["seq"]):
        if incompatible(query,row["note"]):
            return dict(state="weak",decision="abstain",facts=[],route="ledger",
                        hint="已有记录中缺少这个问题所需的依据。")
        if not any(t in fold(query) for t in json.loads(row["triggers"])):
            return hold()
        if not allowed(c, query, row["note"]):
            return hold()
        facts.append(dict(note=row["note"], kind="owner", who="self",
                          speaker=row["speaker"], subject=row["subject"], facet=row["facet"],
                          revision=row["seq"], via="owner_correction"))
    return dict(state="hit", route="ledger", facts=facts)


def allowed(c, query, answer, *, previous=None):
    """Target + owner-selected terms. This is a conservative filter, not an NLU model."""
    folded = fold(answer)
    # Keep query and output distinct: do not match an alias across their boundary.
    rows=matching(c, query)
    if not rows and previous is not None and exists(c):
        # A previous topic can only veto an answer. Follow its current revision
        # after another window changes or retires it. Do not recall any text.
        rows.extend(c.execute("""SELECT e.* FROM ds_events e JOIN ds_events p ON
            e.subject=p.subject AND e.facet=p.facet WHERE p.seq=? AND
            e.state IN ('active','held','retired')""",(previous,)))
    rows.extend(matching(c, answer))
    for row in {r["seq"]:r for r in rows}.values():
        blocked = set(json.loads(row["exclusions"]))
        for old in c.execute("""SELECT exclusions,note FROM ds_events WHERE subject=? AND facet=?
                                AND state='replaced'""", (row["subject"], row["facet"])):
            blocked.update(json.loads(old[0]))
            prior=fold(old[1])
            if len(prior)>=4 and prior in folded and prior not in fold(row["note"]):
                return False
        if row["state"]!="active" and fold(row["note"]) in folded:
            return False
        if row["state"]=="active" and c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ds_restore'").fetchone():
            restored=c.execute("SELECT term FROM ds_restore WHERE seq=?",(row["seq"],)).fetchone()
            if restored:
                blocked.discard(restored[0])
        if any(t in folded for t in blocked):
            return False
    return True


def filter_old(c, query, result):
    if not exists(c):
        return result
    for row in result.get("facts", []) + result.get("references", []):
        ids = [row.get("id"), row.get("example_set")]
        ids.extend(ref.get("id") for ref in row.get("support",()) if type(ref) is dict)
        for k in ids:
            if k and c.execute("""SELECT 1 FROM ds_sources WHERE card=?
                    OR card=(SELECT parent FROM cards WHERE id=?) LIMIT 1""", (k,k)).fetchone():
                return hold()
        if row.get("note") and c.execute("""SELECT 1 FROM ds_sources d
              JOIN cards a ON a.id=d.card AND a.rev=d.rev WHERE a.note=? LIMIT 1""",
                                        (row["note"],)).fetchone():
            return hold()
    if not allowed(c, query, packed(result)):
        return hold()
    return result
