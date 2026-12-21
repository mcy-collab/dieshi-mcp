"""Offline copy only. Never open a previous release for writing."""
from contextlib import closing
from pathlib import Path
import os,re,sqlite3
from .store import VERSION,SCHEMA,courses,postings,situations
from .logic import check

def schema(c):
    return c.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name").fetchall()

def version(c):
    meta=c.execute('SELECT version,owner,scope FROM pilot').fetchall()
    check(len(meta)==1,'试用库信息异常')
    v,owner,scope=meta[0]
    check(v in ('1.0.0-rc10','1.0.0-rc11','1.0.0-rc12','1.0.0-rc13','1.0.0-rc14') and scope in ('private','work') and
          re.fullmatch('[a-z0-9_-]{1,48}',owner),'仅支持 RC10 至 RC14 隔离库')
    return v,owner,scope

def validate_source(source):
    for p in (source.parent,source):
        check(not p.is_symlink() and p.exists(),'源目录或库无效')
        if os.name=='posix':
            st=p.stat()
            check(st.st_uid==os.getuid() and st.st_mode & 0o077==0,'源路径须为本人私有目录和文件')
    check(source.is_file() and source.stat().st_nlink==1,'只接受普通独立文件')
    for ext in ('-wal','-shm','-journal'):
        check(not os.path.lexists(str(source)+ext),'请先退出旧版，核实是否有未完成事务')

def upgrade(old,new):
    folder=Path(old).absolute()
    src=folder/'pilot.sqlite'
    dest=Path(new).absolute()
    validate_source(src)
    check(folder.resolve() not in dest.resolve().parents and dest.resolve()!=folder.resolve(),
          '副本不得放入旧目录')
    check(not os.path.lexists(dest) and dest.parent.is_dir(),'需要不存在的新目录，上级目录须存在')
    with closing(sqlite3.connect(':memory:')) as template:
        template.executescript(SCHEMA+courses.SCHEMA+postings.DDL)
        expected=schema(template)
        template.executescript(situations.DDL)
        scoped=schema(template)
        template.executescript(situations.PAIRS)
        with_pairs=schema(template)
    with closing(sqlite3.connect(src.as_uri()+'?mode=ro',uri=True,timeout=.5)) as old_db:
        old_db.execute('PRAGMA trusted_schema=OFF')
        old_db.execute('PRAGMA query_only=ON')
        old_db.execute('BEGIN')
        check(old_db.execute('PRAGMA journal_mode').fetchone()==('delete',),'不支持在线或日志模式不同的库')
        before,owner,scope=version(old_db)
        has_scope=before in ('1.0.0-rc12','1.0.0-rc13','1.0.0-rc14')
        if has_scope:expected=with_pairs if before=='1.0.0-rc14' else scoped
        check(schema(old_db)==expected,'源库表结构不符')
        check(old_db.execute('PRAGMA integrity_check').fetchall()==[('ok',)],'源库完整性检查失败')
        check(has_scope or not old_db.execute("SELECT 1 FROM cards WHERE lane='context'").fetchone(),'源库包含未知范围记录')
        count=old_db.execute('SELECT count(*) FROM cards').fetchone()[0]
        dest.mkdir(mode=0o700)
        tmp=dest/'staging.sqlite'
        final=dest/'pilot.sqlite'
        try:
            os.close(os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600))
            with closing(sqlite3.connect(tmp)) as c:
                c.execute('PRAGMA trusted_schema=OFF')
                old_db.backup(c)
                check(schema(c)==expected and version(c)==(before,owner,scope))
                c.row_factory=sqlite3.Row
                c.executescript('BEGIN IMMEDIATE;'+(situations.DDL if not has_scope else '')+('' if before=='1.0.0-rc14' else situations.PAIRS))
                if has_scope:
                    c.execute('DELETE FROM context_terms')
                    for row in c.execute("SELECT * FROM cards WHERE lane='context' AND status='active'"):
                        situations.change(c,row,'approve')
                c.execute('DELETE FROM cues')
                c.execute('DELETE FROM dirty')
                c.execute("INSERT INTO dirty SELECT id FROM cards WHERE lane='daily' AND status='active'")
                postings.sync(c)
                c.execute("INSERT INTO log(ts,verb) VALUES(CAST(strftime('%s','now') AS INTEGER),?)",
                          ('upgrade-copy-from-'+before,))
                c.execute('UPDATE pilot SET version=?',(VERSION,))
                check(c.execute('SELECT count(*) FROM cards').fetchone()[0]==count)
                check([x[0] for x in c.execute('PRAGMA integrity_check')]==['ok'])
                c.commit()
            validate_source(src)
            os.link(tmp,final)
        finally:
            for suffix in ('','-journal','-wal','-shm'):
                Path(str(tmp)+suffix).unlink(missing_ok=True)
            if not os.path.lexists(final) and not any(dest.iterdir()):dest.rmdir()
    return dict(previous=before,version=VERSION,scope=scope,cards=count,created=True)
