"""On-disk table layout only. No imports, classifiers or optional code.

The full layout is shared with rc15 readers. Its extension tables are inert
until a reader explicitly uses them. Never run this script on an existing DB.
"""

FORMAT = "1.0.0-rc15"

BASE = """
CREATE TABLE meter(turns INTEGER,kept INTEGER,limited INTEGER,raw_chars INTEGER,block_chars INTEGER,
 added_chars INTEGER,raw_est INTEGER,block_est INTEGER);
INSERT INTO meter VALUES(0,0,0,0,0,0,0,0);
CREATE TABLE usage(rid TEXT PRIMARY KEY,inputs INTEGER,outputs INTEGER,cached INTEGER);
CREATE TABLE pilot(version TEXT NOT NULL, owner TEXT NOT NULL, scope TEXT NOT NULL);
CREATE TABLE cards(id INTEGER PRIMARY KEY AUTOINCREMENT, rev INTEGER DEFAULT 1,
 status TEXT NOT NULL,kind TEXT NOT NULL,note TEXT NOT NULL,tags TEXT NOT NULL,
 topic TEXT NOT NULL,on_day TEXT NOT NULL DEFAULT '', seen TEXT NOT NULL,
 parent INTEGER,parent_rev INTEGER,positive TEXT,negative TEXT,created INTEGER,
 lane TEXT DEFAULT 'daily',who TEXT DEFAULT 'unknown',origin TEXT DEFAULT '',lenses TEXT DEFAULT '');
CREATE TABLE versions(card INTEGER,rev INTEGER,note TEXT,tags TEXT,changed INTEGER,PRIMARY KEY(card,rev));
CREATE TABLE feedback(card INTEGER,rev INTEGER,outcome TEXT,observation TEXT,ts INTEGER);
CREATE TABLE assessed(card INTEGER,rev INTEGER,passed INTEGER,PRIMARY KEY(card,rev));
CREATE TABLE aliases(phrase TEXT PRIMARY KEY,card INTEGER,rev INTEGER,permit INTEGER);
CREATE TABLE separate(a INTEGER NOT NULL,b INTEGER NOT NULL,PRIMARY KEY(a,b),CHECK(a<b));
CREATE TABLE links(src INTEGER,dest INTEGER,PRIMARY KEY(src,dest));
CREATE TABLE receipts(session TEXT,ref TEXT,ts REAL,PRIMARY KEY(session,ref));
CREATE TABLE log(seq INTEGER PRIMARY KEY AUTOINCREMENT,ts INTEGER,verb TEXT,card INTEGER,rev INTEGER);
CREATE TRIGGER no_modify BEFORE UPDATE ON log BEGIN SELECT RAISE(ABORT,'immutable'); END;
CREATE TRIGGER no_remove BEFORE DELETE ON log BEGIN SELECT RAISE(ABORT,'immutable'); END;
"""

PATTERNS = """
CREATE TABLE patterns(source INTEGER PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE triggers(prefix TEXT,source INTEGER,PRIMARY KEY(prefix,source));
CREATE INDEX trigger_cleanup ON triggers(source);
"""

SHELF = """
CREATE TABLE shelf(card INTEGER PRIMARY KEY, expires TEXT NOT NULL, exclusions TEXT NOT NULL, exam TEXT NOT NULL, attempt INTEGER DEFAULT 0);
CREATE TABLE subjects(prefix TEXT,card INTEGER,PRIMARY KEY(prefix,card));
CREATE TABLE marks(card INTEGER PRIMARY KEY,source INTEGER,source_rev INTEGER,round_no INTEGER);
CREATE INDEX course_children ON cards(parent,parent_rev,status);
CREATE INDEX active_by_lane ON cards(lane,status,on_day);
"""

INDEX = """
CREATE TABLE dirty(card INTEGER PRIMARY KEY);
CREATE TABLE trail_stale(card INTEGER PRIMARY KEY);
CREATE TRIGGER mark_trail AFTER INSERT ON dirty BEGIN INSERT OR IGNORE INTO trail_stale VALUES(NEW.card); END;
CREATE TABLE cues(cue TEXT,card INTEGER,PRIMARY KEY(cue,card)) WITHOUT ROWID;
CREATE INDEX cues_card ON cues(card);
CREATE INDEX child_lookup ON cards(parent,status);
CREATE TRIGGER mark_insert AFTER INSERT ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(NEW.id); END;
CREATE TRIGGER mark_update AFTER UPDATE ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(NEW.id); END;
CREATE TRIGGER mark_delete AFTER DELETE ON cards BEGIN INSERT OR IGNORE INTO dirty VALUES(OLD.id); END;
"""

CONTEXT = """
CREATE TABLE contexts(card INTEGER PRIMARY KEY, horizon TEXT NOT NULL, happened TEXT NOT NULL,
    scene TEXT NOT NULL, focus TEXT NOT NULL, avoid TEXT NOT NULL);
CREATE TABLE context_terms(cue TEXT,card INTEGER,axis INTEGER,PRIMARY KEY(cue,card,axis)) WITHOUT ROWID;
CREATE INDEX by_context ON context_terms(card);
"""

PAIRS = """
CREATE TABLE paired(id INTEGER PRIMARY KEY AUTOINCREMENT, card INTEGER NOT NULL,
    a TEXT NOT NULL, b TEXT NOT NULL, UNIQUE(card,a,b));
"""

LAYOUT = BASE + PATTERNS + SHELF + INDEX + CONTEXT + PAIRS
