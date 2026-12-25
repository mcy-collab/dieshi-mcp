"""One private pilot per directory. SQLite writes use short immediate transactions."""
import json,os,sqlite3,time
from pathlib import Path
from contextlib import contextmanager
from .transition import threshold
from .evidence import qualify
from . import followup,situations,reading,postings,phrases,adaptive,timeline,lenses as facets,courses
from .weave import plan,weave,relationship_axes
from .trails import request,explore
from .logic import (check,day,tags,tag_keys,identifier_query,validate,norm,hits,datetime,BJ,SECRET,blocked,
                    candidate,classify,BROAD,TOPICS,target,delta,re,misplaced)
from .version import RELEASE, DB_FORMAT
from dieshi_core import ledger
VERSION=DB_FORMAT  # compatibility for existing offline callers
from dieshi_core import schema as _layout
SCHEMA = _layout.BASE
_STANCE = re.compile(
    r'(?P<neg>(?:不再|并非|没有?|不|未)(?:那么|这么|太|很|再|是|怎么)*)?'
    r'(?P<verb>讨厌|反感|喜欢|喜爱|偏爱|爱吃|想要|害怕)')


def preference_conflict(q, result):
    """Check matching attitude verbs, without turning a tag into a belief."""
    rows = result.get('facts') or result.get('references')
    if not rows or adaptive.preference(q):
        return False
    if re.search(r'改观了|改变了看法|看法变了',q) and any(_STANCE.search(row['note']) for row in rows):
        return True
    def positions(sentence):
        # A question about a prior belief does not assert its opposite.
        text = re.sub(r'以前是不是|是不是|是否|有没有', '', sentence)
        for m in _STANCE.finditer(text):
            v = m['verb']
            family = 'preference' if v in ('喜欢','喜爱','偏爱','反感','讨厌') else v
            part = re.split(r'[，,。！？?!；;]|但是|但|却|也|而且|同时|不过',text[m.end():],maxsplit=1)[0]
            obj = re.sub(r'^(?:上了|上|了)|[吗呢吧啊了呀]+$', '', norm(part))
            yield family, (v not in ('反感','讨厌')) != bool(m['neg']), obj
    prior = {item for row in rows for item in positions(row['note'])}
    return any(a == b and x != y and (left in right or right in left)
               for a,x,left in positions(q) for b,y,right in prior)


def today():
    return datetime.now(BJ).date().isoformat()

def initialize(root,scope='private',owner='local-trial'):
    check(scope in ('private','work') and re.fullmatch('[a-z0-9_-]{1,48}',owner))
    d=Path(root).absolute()
    d.mkdir(mode=0o700,parents=True,exist_ok=False)
    path=d/'pilot.sqlite'
    fd=os.open(str(path),os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    db=sqlite3.connect(path)
    try:
        db.executescript(SCHEMA+courses.SCHEMA+postings.DDL+situations.DDL+situations.PAIRS)
        db.execute('INSERT INTO pilot VALUES(?,?,?)',(VERSION,owner,scope))
        db.commit()
    finally:db.close()
    return Store(d)

class Store:
    def __init__(self,root):
        self.home=Path(root).absolute()
        self.path=self.home/'pilot.sqlite'
        check(self.home.is_dir() and not self.home.is_symlink() and self.path.is_file() and not self.path.is_symlink(),'请使用独立试用目录')
        if os.name=='posix':
            for entry in (self.home,self.path):
                st=entry.stat()
                check(not st.st_mode & 0o077 and st.st_uid==os.getuid(),'试用目录或文件权限不符')
            check(self.path.stat().st_nlink==1,'不接受硬链接')
        self._file_identity = self._identity()
        with self.tx() as db:
            row,=db.execute('SELECT * FROM pilot').fetchall()
            v,self.owner,self.scope=row
            check(v==VERSION and self.scope in ('private','work'),'库版本不符')

    def _identity(self):
        result=[]
        for entry in (self.home,self.path):
            info=entry.stat()
            check(not entry.is_symlink() and (entry != self.path or info.st_nlink==1))
            if os.name=='posix':
                check(not info.st_mode & 0o077 and info.st_uid==os.getuid(),'试用目录或文件权限不符')
            result.append((info.st_dev,info.st_ino))
        return result

    indexed=True
    combine=True
    encoder=None
    external=None
    concepts=None

    def bind_concepts(self,groups):
        from .concepts import Concepts
        check(self.scope=='private')
        self.concepts=Concepts(groups) if groups is not None else None

    def annotate(self,card,rev,nature,*,after=None,relation=None):
        from .context import annotate
        annotate(self,card,rev,nature,after=after,relation=relation)

    def bind_local(self,encode):
        check(self.scope=='private' and (encode is None or callable(encode)))
        self.encoder=encode

    @contextmanager
    def tx(self,write=False):
        check(self._identity()==self._file_identity,'原库已切换，请检查绑定')
        db=sqlite3.connect(self.path.as_uri()+('?mode=rw' if write else '?mode=ro'),timeout=.6,uri=True)
        db.row_factory=sqlite3.Row
        try:
            db.execute('pragma trusted_schema=OFF')
            if write:db.execute('pragma secure_delete=ON')
            db.execute('begin immediate' if write else 'begin')
            if hasattr(self,'owner'):
                check([tuple(r) for r in db.execute('SELECT * FROM pilot')]==[(VERSION,self.owner,self.scope)],
                      '资料库绑定已变化')
                ledger.exists(db)
            yield db
            if write:postings.sync(db)
            check(self._identity()==self._file_identity,'原库已切换，请检查绑定')
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:db.close()

    def audit(self,db,verb,k,rev):
        db.execute('INSERT INTO log(ts,verb,card,rev) VALUES(?,?,?,?)',(int(time.time()),verb,k,rev))

    def status(self):
        with self.tx() as db:
            return dict(version=DB_FORMAT,db_format=DB_FORMAT,release=RELEASE,scope=self.scope,counts=dict(db.execute('SELECT status,count(*) FROM cards GROUP BY status')))
    def cards(self):
        with self.tx() as db:
            details={r['card']:dict(r) for r in db.execute('SELECT * FROM contexts')}
            for key,i,a,b in db.execute('SELECT card,id,a,b FROM paired ORDER BY id'):
                details[key].setdefault('pairs',[]).append(dict(id=i,words=[a,b]))
            return [dict(r,context=details[r['id']]) if r['id'] in details else dict(r)
                    for r in db.execute('SELECT * FROM cards ORDER BY id')]
    def history(self):
        with self.tx() as db:return [dict(r) for r in db.execute('SELECT * FROM log ORDER BY seq DESC LIMIT 100')]
    def get(self,db,k,rev):
        r=db.execute('SELECT * FROM cards WHERE id=?',(k,)).fetchone()
        check(r and r['rev']==rev,'编号或版本已失效')
        return r

    def add(self,note,tags_text,topic='custom',on_day='',kind='proposal',seen=None,
            parent=None,rev=None,positive=None,negative=None,lane='daily',who='unknown',origin='',lenses=''):
        if lenses:
            check(kind=='owner' and lane=='daily' and self.scope=='private' and topic!='tone')
            lenses=','.join(facets.parse(lenses))
        check(lane in ('daily','story','study','archive','event') and who in ('self','agent','us','unknown'))
        check(self.scope=='private' or (lane in ('daily','study','event') and who=='unknown'))
        if lane=='event':
            check(on_day and kind=='owner','事件需要具体日期和本人登记')
            timeline.event_note(note)
        if origin:origin=validate(origin,90)
        if lane!='daily':check(origin and topic=='custom','请标明出处')
        if kind=='lesson':check(self.scope=='private')
        check(kind in ('proposal','auto','lesson','fixture','owner','report'))
        note=validate(note); t=tags(tags_text);seen=seen or today();day(seen)
        check(topic in TOPICS and (topic!='tone' or self.scope=='private'))
        if on_day:day(on_day)
        if kind in ('proposal','auto','lesson','report'):check(not blocked(note),'该内容不进入候选')
        if kind=='lesson':
            validate(positive,180);validate(negative,180)
            check(not blocked(positive) and not blocked(negative) and hits(positive,t) and not hits(negative,t),'方法未通过正反例')
        else:check(parent is None)
        with self.tx(True) as db:
            if kind=='lesson':
                c=self.get(db,parent,rev)
                check(c['status']=='active' and c['parent'] is None and c['topic']!='tone' and norm(note)!=norm(c['note']),'原卡无效或复述相同')
                on_day=c['on_day']
                check(c['lane'] in ('daily','study','reading'),'作品与归档不能生成生活方法')
                lane,who,origin=c['lane'],c['who'],c['origin']
            existing=db.execute('SELECT id,status,rev FROM cards WHERE note=? AND tags=? AND topic=? AND on_day=? AND parent IS ? AND parent_rev IS ? AND lane=? AND who=? AND origin=? AND lenses=? AND positive IS ? AND negative IS ? AND status IN ("pending","active","paused")',(note,t,topic,on_day,parent,rev,lane,who,origin,lenses,positive,negative)).fetchone()
            if existing:return dict(existing)
            check(db.execute("SELECT COUNT(*) FROM cards WHERE status='pending'").fetchone()[0]<100,'待核队列已满')
            k=db.execute("""INSERT INTO cards(status,kind,note,tags,topic,on_day,seen,parent,parent_rev,positive,negative,created)
                VALUES('pending',?,?,?,?,?,?,?,?,?,?,?)""",(kind,note,t,topic,on_day,seen,parent,rev,positive,negative,int(time.time()))).lastrowid
            db.execute("UPDATE cards SET lane=?,who=?,origin=?,lenses=? WHERE id=?",(lane,who,origin,lenses,k))
            self.audit(db,'propose',k,1)
            return dict(id=k,rev=1,status='pending')

    def paraphrase(self,k,rev,positive,negative):
        # Store a dependent candidate. Approval, staleness and withdrawal use
        # the same transactional lifecycle as lessons. Only active example fragments enter local cues.
        check(self.scope=='private','仅在私人试验库启用')
        pos,neg=phrases.validate_set(positive,negative)
        with self.tx(True) as db:
            base=self.get(db,k,rev)
            check(base['status']=='active' and not base['parent'] and base['topic']!='tone'
                  and base['kind']!='report' and base['lane']=='daily','需要已确认的原始资料')
            row=db.execute("""SELECT id,status,rev FROM cards WHERE kind='paraphrase' AND
                 parent=? AND parent_rev=? AND positive=? AND negative=?
                 AND status IN ('pending','active','paused')""",(k,rev,pos,neg)).fetchone()
            if row:return dict(row)
            check(db.execute("SELECT COUNT(*) FROM cards WHERE status='pending'").fetchone()[0]<100,'待核队列已满')
            new=db.execute("""INSERT INTO cards(status,kind,note,tags,topic,on_day,seen,parent,parent_rev,positive,negative,created)
                VALUES('pending','paraphrase','换说法练习','内部例句','custom',?,?,?,?,?,?,?)""",
                (base['on_day'],today(),k,rev,pos,neg,int(time.time()))).lastrowid
            self.audit(db,'propose-paraphrase',new,1)
            return dict(id=new,rev=1,status='pending')

    def observe(self,q,ref=None):
        ref=ref or today()
        c=candidate(q,ref)
        if not c:return {'status':'skipped'}
        return self.add(c['note'],c['tags'],c['topic'],c['on_day'],'auto',ref)

    def revisions(self,k):
        with self.tx() as db:
            return [dict(r) for r in db.execute('SELECT * FROM versions WHERE card=? ORDER BY rev',(k,))]

    def assess(self,k,rev,good,bad):
        # Independent cases must differ from the examples. No automatic approval.
        for value in (good,bad):
            validate(value,180)
            check(not blocked(value))
        with self.tx(True) as db:
            c=self.get(db,k,rev)
            check(c['status']=='pending' and c['kind']=='lesson')
            check(len(set(map(norm,(good,bad,c['positive'],c['negative']))))==4,'请用新的正反例')
            passed=hits(good,c['tags']) and not hits(bad,c['tags'])
            db.execute('INSERT OR REPLACE INTO assessed VALUES(?,?,?)',(k,rev,int(passed)))
            self.audit(db,'check-pass' if passed else 'check-fail',k,rev)
            return dict(passed=passed,status='pending')

    def manage(self,op,k,rev,note=None,tag=None):
        with self.tx(True) as db:
            return self._manage(db,op,k,rev,note,tag)

    def _manage(self,db,op,k,rev,note=None,tag=None):
        c=self.get(db,k,rev)
        check(c['status']!='archived' or op=='remove','请在归档区恢复或删除')
        courses.guard(db,c,op)
        situations.change(db,c,op)
        if op=='approve':
            check(c['status']=='pending')
            if c['kind']=='lesson' and c['lane'] in ('study','course','reading'):
                check(db.execute('SELECT 1 FROM assessed WHERE card=? AND rev=? AND passed=1',(k,rev)).fetchone(),'方法须先用新正反例复测')
            if c['parent']:
                base=self.get(db,c['parent'],c['parent_rev'])
                check(base['status']=='active','原卡不可用')
            db.execute("UPDATE cards SET status='active',rev=rev+1 WHERE id=?",(k,))
        elif op in ('pause','resume'):
            check(c['status']==('active' if op=='pause' else 'paused'))
            db.execute('UPDATE cards SET status=?,rev=rev+1 WHERE id=?',('paused' if op=='pause' else 'active',k))
        elif op in ('correct','evolve'):
            check(c['lane']!='reading' and not c['parent'] and c['status']!='stale')
            if c['lane']=='event':
                check(op=='correct','新事件请单独记卡')
                timeline.event_note(note)
            if op=='evolve':
                check(c['status']=='active')
                db.execute('INSERT INTO versions VALUES(?,?,?,?,?)',(k,rev,c['note'],c['tags'],int(time.time())))
            db.execute("UPDATE cards SET note=?,tags=?,lenses='',kind='owner',topic=CASE WHEN topic='tone' THEN topic WHEN tags<>? THEN 'custom' ELSE topic END,rev=rev+1 WHERE id=?",(validate(note),tags(tag or c['tags']),tags(tag or c['tags']),k))
        elif op=='remove':
            from .context import enabled
            if enabled(db):
                # Removing a resolution must not revive a superseded story.
                db.execute("""INSERT OR REPLACE INTO card_context(card,rev,nature)
                            SELECT src,0,'opinion' FROM context_edges WHERE dest=?""",(k,))
            db.execute('DELETE FROM feedback WHERE card=? OR card IN (SELECT id FROM cards WHERE parent=?)',(k,k))
            db.execute('DELETE FROM versions WHERE card=?',(k,))
            db.execute('DELETE FROM assessed WHERE card=? OR card IN (SELECT id FROM cards WHERE parent=?)',(k,k))
            db.execute('DELETE FROM cards WHERE id=?',(k,))
        else:raise ValueError('未知操作')
        for (child,r) in db.execute('SELECT id,rev FROM cards WHERE parent=?',(k,)).fetchall():
            if op=='remove':
                db.execute('DELETE FROM cards WHERE id=?',(child,))
            else:
                db.execute("UPDATE cards SET status='stale',rev=rev+1 WHERE id=?",(child,))
            db.execute('DELETE FROM aliases WHERE card=?',(child,))
            db.execute('DELETE FROM links WHERE src=? OR dest=?',(child,child))
            self.audit(db,'remove-dependent' if op=='remove' else 'invalidate',child,r+1)
        db.execute('DELETE FROM aliases WHERE card=?',(k,))
        if op in ('correct','evolve','remove'):
            if op!='remove':followup.suspend(db,k)
            db.execute('DELETE FROM separate WHERE a=? OR b=?',(k,k))
            db.execute('DELETE FROM links WHERE src=? OR dest=?',(k,k))
        self.audit(db,op,k,rev+1)
        return dict(id=k,action=op,rev=rev+1)

    def feedback(self,k,rev,ok,observation):
        """Owner-reported outcome, never projected as proof or a personal fact."""
        check(type(ok) is bool and self.scope=='private')
        note=validate(observation,180)
        with self.tx(True) as db:
            c=self.get(db,k,rev)
            check(c['status']=='active' and (c['topic']=='tone' or c['kind'] in ('lesson','paraphrase')))
            verdict='worked' if ok else 'retry'
            db.execute('INSERT INTO feedback VALUES(?,?,?,?,?)',(k,rev,verdict,note,int(time.time())))
            if not ok:
                # A failed exercise must go through a new proposal. A tone
                # preference is paused until its owner chooses another wording.
                status='paused' if c['topic']=='tone' else 'stale'
                db.execute('UPDATE cards SET status=?,rev=rev+1 WHERE id=?',(status,k))
                db.execute('DELETE FROM aliases WHERE card=?',(k,))
                db.execute('DELETE FROM links WHERE src=? OR dest=?',(k,k))
            self.audit(db,verdict,k,rev+int(not ok))
            return dict(outcome=verdict,parent=c['parent'])
    def outcomes(self):
        with self.tx() as db:
            return [dict(row) for row in db.execute('SELECT * FROM feedback ORDER BY rowid DESC LIMIT 100')]

    def refocus(self,k,rev,items):
        check(self.scope=='private')
        lenses=','.join(facets.parse(items))
        with self.tx(True) as db:
            c=self.get(db,k,rev)
            check(c['lane']=='daily' and c['status']=='active' and not c['parent']
                  and c['topic']!='tone' and c['kind']!='report')
            db.execute("UPDATE cards SET lenses=?,rev=rev+1 WHERE id=?",(lenses,k))
            # The evidence text did not change. Advance dependent revisions
            # atomically so concurrent editors cannot apply stale edits.
            db.execute("UPDATE cards SET parent_rev=? WHERE parent=? AND parent_rev=?",(rev+1,k,rev))
            db.execute("UPDATE aliases SET rev=? WHERE card=? AND rev=?",(rev+1,k,rev))
            self.audit(db,'refocus',k,rev+1)
            return dict(id=k,rev=rev+1)

    def teach(self,k,rev,phrase,permit):
        validate(phrase,250)
        check(not blocked(phrase) and norm(phrase))
        with self.tx(True) as db:
            c=self.get(db,k,rev)
            check(c['lane']!='context' and c['status']=='active' and c['topic']!='tone' and c['kind']!='paraphrase')
            db.execute('INSERT OR REPLACE INTO aliases VALUES(?,?,?,?)',(norm(phrase),k,rev,int(permit)))
            self.audit(db,'alias' if permit else 'veto',k,rev)

    def link(self,k,rev,dest,dest_rev):
        with self.tx(True) as db:
            self._link(db,k,rev,dest,dest_rev)
            if followup.exists(db):
                db.execute("DELETE FROM link_review WHERE src=? AND dest=?",(k,dest))

    def _link(self,db,k,rev,dest,dest_rev):
        check(k!=dest)
        for i,r in [(k,rev),(dest,dest_rev)]:
            c=self.get(db,i,r)
            check(c['lane']!='context' and c['status']=='active' and c['topic']!='tone' and c['kind']!='paraphrase')
        db.execute('INSERT OR IGNORE INTO links VALUES(?,?)',(k,dest))
        self.audit(db,'link-to-'+str(dest),k,rev)


    def separate(self,k,rev,dest,dest_rev,undo=False):
        """Operator-only negative feedback on inferred bridges, in either direction."""
        check(k!=dest and type(undo) is bool)
        a,b=sorted((k,dest))
        with self.tx(True) as db:
            for i,r in ((k,rev),(dest,dest_rev)):
                c=self.get(db,i,r)
                check(c['lane']!='context' and c['status']=='active' and c['topic']!='tone' and
                      not c['parent'] and c['kind'] not in ('report','lesson'),'只能调整有效的原始记录')
            if undo:
                n=db.execute('DELETE FROM separate WHERE a=? AND b=?',(a,b)).rowcount
            else:
                n=db.execute('INSERT OR IGNORE INTO separate VALUES(?,?)',(a,b)).rowcount
            if n:self.audit(db,('restore-trail-' if undo else 'separate-trail-')+str(dest),k,rev)
        return dict(changed=bool(n),separated=not undo)

    def tone_window(self,session,quiet=False,expected=None):
        """Serialize delivery attempts across hook processes. No message content."""
        check(self.scope=='private' and type(session) is str and 0<len(session)<=200)
        with self.tx(True) as c:
            now=time.time()
            c.execute('DELETE FROM receipts WHERE ts<?',(now-900,))
            if not quiet:
                if c.execute("SELECT 1 FROM receipts WHERE session=? AND ref IN ('!quiet','!tone')",(session,)).fetchone():
                    return False
                live=c.execute("""SELECT note FROM cards WHERE topic='tone' AND lane='daily'
                                 AND status='active' AND (on_day='' OR on_day=?)""",(today(),)).fetchall()
                if not expected or [r[0] for r in live]!=[expected]:return False
            c.execute('INSERT OR REPLACE INTO receipts VALUES(?,?,?)',(session,'!quiet' if quiet else '!tone',now))
            return True

    def event(self,session,ref):
        check(ref not in ('!quiet','!tone'))
        check(isinstance(session,str) and isinstance(ref,str) and 0<len(ref)<=200 and 0<len(session)<=200)
        with self.tx(True) as db:
            now=time.time()
            db.execute('DELETE FROM receipts WHERE ts<?',(now-900,))
            db.execute('INSERT OR IGNORE INTO receipts VALUES(?,?,?)',(session,ref,now))

    def protected(self, query):
        """Check registered topics without returning facts or enabling capture."""
        with self.tx() as c:
            return bool(ledger.matching(c, query))

    def recall(self,q,ref=None,session='',warm=False,literal=False,mode='full',*,_lesson=None,_interaction='auto',_review=False):
        from .governance import finalize
        if _review:
            from .review import route
            if (_review is not True or type(q) is not str or len(q) > 160
                    or self.scope != 'private' or literal or mode != 'full' or ref is not None
                    or route(q) is not True):
                return dict(state='skip',facts=[])
        # Apply an owner's current revision before consulting any optional source.
        check(type(q) is str and 0 < len(q.strip()) <= 1200)
        if ref is not None:
            day(ref)
        check(mode in ('full','lexical','classic'))
        def decision(c):
            active = ledger.project(c, q)
            if active is not None and (blocked(q) or adaptive.denied(q) or
                    misplaced(q) or c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0",
                                              (norm(q),)).fetchone()):
                return dict(state='skip',facts=[])
            return active
        with self.tx() as c:
            current = decision(c)
            if current is not None:
                if _lesson is not None:
                    _lesson.clear()
                return current
        # All owner writes to facts, aliases and references advance this clock.
        # Never keep a DB transaction open across host code.
        epoch = None
        source = self.external
        encoder = self.encoder
        if source is not None or encoder is not None:
            with self.tx() as c:
                epoch = c.execute('SELECT max(seq) FROM log').fetchone()[0]
        value=self._recall(q,ref,session,warm,literal,mode,_lesson=_lesson,_interaction=_interaction,_review=_review)
        if (self.concepts is not None and not literal and mode=="full" and ref is None
                and value['state']=='miss' and not value.get('decision') and not value.get('tone')
                and not value.get('intent') and not value.get('calculation')):
            value=self.concepts.lookup(self,q) or value
            if preference_conflict(q,value):
                value=dict(state='weak',decision='abstain',facts=[],hint='请核对当前偏好。')
        result=finalize(self,q,value,external=not _review and not literal and mode=="full" and ref is None)
        if result.get('route') == 'external' or result.get('duplicate_evidence') or (encoder is not None and (
                result.get('facts') or result.get('references'))):
            with self.tx() as c:
                if ((source is None and result.get('route')=='external') or
                        self.external is not source or self.encoder is not encoder or
                        c.execute('SELECT max(seq) FROM log').fetchone()[0] != epoch or
                        c.execute('SELECT 1 FROM aliases WHERE phrase=? AND permit=0',(norm(q),)).fetchone()):
                    result = dict(state='skip',facts=[])
        from .context import qualify as contextualize
        result=contextualize(self,result)
        from .logic import daily_conflict
        if daily_conflict(q,result):
            result=ledger.hold()
        # Re-read after an encoder/external callback, and suppress stale derivatives.
        with self.tx() as c:
            result = decision(c) or ledger.filter_old(c, q, result)
        if _lesson is not None and result is not value:
            _lesson.clear()
        return result

    def _recall(self,q,ref=None,session='',warm=False,literal=False,mode='full',*,_lesson=None,_interaction='auto',_review=False):
        value=self._query(q,ref,session,warm,literal,mode,_lesson=_lesson,_interaction=_interaction,_review=_review)
        # Teaching queries can explicitly require a negative condition.
        if (not q.startswith(('查资料：','查作品：','查事件：','查文档：','找方法：','查书架：','练习题：'))
                and preference_conflict(q, value)):
            return dict(state='weak',facts=[],decision='abstain',hint='偏好可能有变化，请核对当前说法。')
        # Exact denials, conflict, numeric, date or event questions never
        # fall through into the collection of teaching material.
        if (value['state']=='miss' and mode!='classic' and not literal and
                not value.get('decision') and not value.get('tone') and
                re.match(r'^(?:请问)?(?:如何|怎样|怎么做|学一下|.{2,20}怎么(?:做|处理|修|解|算))',q) and
                not re.search(r'我|她|(?<!其)他|谁|多少|几点|别查|停止|隐私',q) and
                not adaptive.WHEN.search(q) and not adaptive.intent(q) and len(q)<=110):
            lesson=self._query('查资料：'+q,ref)
            if lesson['state']!='miss':
                lesson['route']='local_study'
                return lesson
            if self.scope=='private':
                outer=courses.lookup(self,q,_lesson=_lesson)
                if outer['state']!='miss':return outer
                if mode=='full':
                    with self.tx() as c:
                        analogy=courses.transfer.lookup(c,q,today())
                    if analogy['state']!='miss':return analogy
                    excerpt=reading.lookup(self,q)
                    if excerpt['state']!='miss':return excerpt
        return value

    def _query(self,q,ref=None,session='',warm=False,literal=False,mode='full',*,_lesson=None,_interaction='auto',_review=False):
        check(type(q) is str and 0<len(q.strip())<=1200)
        ref=today() if ref is None else ref
        day(ref)
        check(mode in ('full','lexical','classic'))
        extended=self.scope=='private' and not literal and mode!='classic'
        special=extended and adaptive.preference(q)
        from .logic import misplaced
        if self.scope=='private' and misplaced(q) and not q.startswith(
                ('查文档：','查资料：','查作品：','练习题：','查书架：','找方法：')):
            return dict(state='skip',facts=[])
        if adaptive.denied(q):return dict(state='skip',facts=[])
        if re.search('不希望.{0,6}(?:记|查|存|翻|提|说)|别.{0,4}(?:检索|调用记忆)|勿查|无需查|不准查|不查记忆|关闭记忆',q):return dict(state='skip',facts=[])
        if blocked(q) and not special:return dict(state='skip',facts=[])
        validate(q,1200)
        if q.startswith('查文档：'):
            if not extended or mode!='full':return dict(state='skip',facts=[])
            return reading.lookup(self,q[4:].strip())
        if q.startswith('找方法：'):
            if not extended or mode!='full':return dict(state='skip',facts=[])
            with self.tx() as c:
                return courses.transfer.lookup(c,q[4:].strip(),today())
        if q.startswith(('查书架：','练习题：')):
            return courses.lookup(self,q[4:].strip(),exercise=q.startswith('练习题：'),_lesson=_lesson)
        if q.startswith('查交叉：'):return facets.lookup(self,q[4:],ref)
        if q.startswith('查事件：'):return timeline.lookup(self,q[4:],ref)
        lane='daily'
        if q.startswith(('查作品：','查资料：')):
            lane='story' if q.startswith('查作品：') else 'study'
            if self.scope=='work' and lane=='story':return dict(state='skip',facts=[])
            q=validate(q[4:])
        event_date=target(q,ref)
        out=dict(state='miss',reference_day=ref,event_day=event_date,facts=[])
        calc=delta(q)
        if calc:out['calculation']=calc
        with self.tx() as db:
            alias=db.execute('SELECT * FROM aliases WHERE phrase=?',(norm(q),)).fetchone()
            if _review and alias and not alias['permit']:
                return dict(state='skip',facts=[])
            identifier=''
            if lane=='daily' and not literal and mode=='full' and not alias:
                identifier=identifier_query(q)
            lookup=identifier or q
            incomplete=followup.waiting(db)
            separated={(a,b) for a,b in db.execute('SELECT a,b FROM separate')}
            trail=request(q,self.scope) if not literal else None
            axes = relationship_axes() if _review else plan(q,self.scope)
            fast=(self.indexed and lane=='daily' and len(q)<=256 and not alias
                  and not self.encoder and not axes and (not trail or postings.trail_ready(db))
                  and not db.execute("SELECT 1 FROM dirty LIMIT 1").fetchone())
            if fast:
                try:
                    rows,links=postings.shortlist(db,lookup,event_date,warm,graph=True,trail=trail)
                except postings.TooBroad:
                    # A complete identifier can share a prefix with thousands of
                    # rows. Never choose a subset or ignore rare bridge edges.
                    if not trail or not re.fullmatch(r'[一-鿿]{0,12}[a-z]+[0-9]{3,18}(?:的事)?[。?？]?',trail):
                        return dict(out,state='partial',decision='abstain',references=[],truncated=True,
                                    hint='回顾线索过多，请补充限定词或日期。')
                    fast=False
            if (_review and self.indexed and not alias and not identifier
                    and not db.execute("SELECT 1 FROM dirty LIMIT 1").fetchone()):
                # This path returns through weave before any link expansion.
                rows, links = postings.review_rows(db, axes, event_date), []
            elif not fast:
                links=list(db.execute('SELECT src,dest FROM links ORDER BY src,dest'))
                rows={r['id']:dict(r) for r in db.execute("""SELECT * FROM cards WHERE status='active' AND lane=? AND (on_day='' OR on_day=?)""",(lane,event_date))}
            context=None
            if extended and mode=='full' and lane=='daily' and not alias and not calc and not axes:
                context=situations.lookup(db,q,ref,event_date,self.indexed)
            busy=False
            minimum=threshold(q,_interaction) if warm and session and self.scope=='private' else None
            if minimum is not None:
                now=time.time()
                busy=not db.execute("""SELECT 1 FROM receipts WHERE session=? AND ref IN ('!quiet','!tone')
                                     AND ts>=?""",(session,now-900)).fetchone() and db.execute(
                    "SELECT COUNT(*) FROM receipts WHERE session=? AND ref NOT IN ('!quiet','!tone') AND ts BETWEEN ? AND ?",
                    (session,now-900,now)).fetchone()[0]>=minimum
        for k,r in list(rows.items()):
            if r['parent'] and rows.get(r['parent'],{}).get('rev')!=r['parent_rev']:del rows[k]
        pool={k:r for k,r in rows.items() if r['topic']!='tone' and r['kind']!='paraphrase'}
        chosen=[k for k,r in pool.items() if hits(lookup,r['tags'])]
        if identifier:
            # Suffix matches can refer to a different object. Require the complete key.
            key=('joined',norm(identifier))
            chosen=[k for k in chosen if key in tag_keys(pool[k]['tags'])]
            if not chosen:
                return dict(out,hint='请按一个物件的完整名称查询编号。')
        if lane=='daily' and extended:
            # A positive label can literally occur inside its own negation.
            # Do not let a substring such as 喜欢被安排 outrank a clear aversion.
            masked=re.sub(r'不(?:愿意|喜欢|讨厌|反感|想)被','。',q)
            if masked!=q:
                chosen=[k for k in chosen if hits(masked,pool[k]['tags'])]
                if not special and re.search(r'不(?:讨厌|反感)被',q):
                    return dict(out,state='weak',decision='abstain',hint='不能用这句话断定现在的偏好。')
        via='tags'
        if alias and pool.get(alias['card'],{}).get('rev')==alias['rev']:
            if not alias['permit']:return dict(state='skip',facts=[])
            chosen=[alias['card']];via='alias'
        if lane!='daily':
            # Reference libraries cannot certify a personal fact or trigger tone.
            if not chosen and not literal:
                from .trails import terms
                spans=set(terms(q))
                chosen=[k for k,c in pool.items() if spans.intersection(terms(c['note']))]
            if not chosen:return out
            chosen=list(dict.fromkeys(i for k in chosen for i in (pool[k]['parent'],k) if i))
            if incomplete.intersection(chosen):return followup.hold()
            if len(chosen)>5:return dict(state='weak',decision='abstain',facts=[],hint='请缩小范围')
            refs=[]
            for k in chosen:
                c=pool[k]
                row=dict(note=c['note'],kind=c['kind'],lane=lane,origin=c['origin'])
                if self.scope=='private':row.update(id=k,rev=c['rev'],who=c['who'])
                if self.scope=='work':row.pop('origin',None)
                elif c['parent']:row['source_id']=c['parent']
                refs.append(row)
            return dict(state='partial',decision='reference_only',facts=[],references=refs,
                        hint='作品情节不得推断为现实经历。' if lane=='story' else '教材与复述只供核对，优先使用原文。')
        if context:
            if chosen:return dict(state='weak',decision='abstain',facts=[],hint='情境和普通记录同时命中，请限定查询范围。')
            return context
        if not literal and via!="alias":
            def sourced(res):
                if followup.unresolved(res.get('references', ()), pool, incomplete):
                    return followup.hold()
                if self.scope=='private':
                    for r in res.get('references',[]):
                        c=pool[r['id']]
                        if c['origin']:r['origin']=c['origin']
                        if c['who']!='unknown':r['who']=c['who']
                return res
            if axes:return sourced(weave(out,axes,pool,self.scope))
            if not calc:
                if extended and not special and not adaptive.intent(q) and adaptive.shifted(q):
                    if not chosen:return out
                    guarded={r['parent'] for r in rows.values() if r['kind']=='paraphrase'}
                    if guarded.intersection(chosen):return dict(out,state='weak',decision='abstain',hint='请先确认说话人和上下文。')
                excluded=phrases.blocked_parents(adaptive.question(q) if special else q,rows,self.scope)
                if excluded:
                    pool={k:c for k,c in pool.items() if k not in excluded and c['parent'] not in excluded}
                    chosen=[k for k in chosen if k in pool]
                subject=request(q,self.scope)
                original=explore(subject,out.copy(),pool,self.scope,separated) if subject else None
                direct=chosen if not subject else [x.get('id') for x in original.get('references',[])]
                suggestion=phrases.match(q,rows,self.scope,out.copy(),direct)
                # A clash must not silently fall through to a weaker text hit.
                if suggestion and suggestion['state']=='weak':return suggestion
                if subject and original['state']!='miss':return sourced(original)
                if suggestion and (subject or not chosen):return sourced(suggestion)
                if extended and not chosen:
                    if mode=='full' and not adaptive.question(q):
                        extra=adaptive.expressed(q,rows,pool,out.copy())
                        if extra:return sourced(extra)
                    extra=adaptive.infer(q,rows,pool,out.copy(),model=mode=='full',combine=self.combine,encoder=self.encoder if mode=='full' else None)
                    if extra:return sourced(extra)
                if subject:return sourced(original)
                if special and not chosen:return out
        if not chosen and not literal:
            topic=classify(q)
            if topic in BROAD and re.search(BROAD[topic],q):
                chosen=[k for k,r in pool.items() if r['topic']==topic]
                via='model'
        def conflict(ids):
            grouped={}
            for i in ids:
                c=pool[i]
                # An exact tag clash remains a clash across topic labels.
                for group in tag_keys(c['tags']):
                    grouped.setdefault(group,set()).add(c['note'])
                if c['topic']!='custom':
                    grouped.setdefault(('topic',c['topic']),set()).add(c['note'])
            return any(len(notes)>1 for notes in grouped.values())
        if conflict(chosen):return dict(state='conflict',facts=[],hint='有多条不同记录，请核对后再答。')
        direct=set(chosen)
        if len(chosen)>5:return dict(state='conflict',facts=[],hint='命中范围过宽，请缩小问题。')
        if not literal and not identifier:
            for _ in range(2):
                previous=set(chosen)
                for a,b in links:
                    if a not in previous or b not in pool or b in chosen:
                        continue
                    if conflict(chosen+[b]):
                        return dict(state='conflict',facts=[],hint='关联记录有冲突，请核对后再答。')
                    if len(chosen)<5:chosen.append(b)
        if incomplete.intersection(chosen):
            return followup.hold()
        for k in chosen[:5]:
            c=pool[k]
            fact=dict(note=c['note'],kind=c['kind'],on_day=c['on_day'])
            if self.scope=='private':fact.update(id=k,rev=c['rev'],record_day=c['seen'],via=via if k in direct else 'link')
            if self.scope=='private':
                if c['origin']:fact['origin']=c['origin']
                if c['who']!='unknown':fact['who']=c['who']
            out['facts'].append(fact)
        if chosen:out['state']='hit'
        if busy:
            options=[c['note'] for c in rows.values() if c['topic']=='tone']
            if len(options)==1:out['tone']=options[0]
        if not chosen and calc:out['state']='calculation'
        if not chosen and not calc and not out.get('tone'):
            out['hint']='缺少可用依据。核对原话或请主人补充，不能把猜测当作事实。'
        return qualify(q,out,len(direct))
