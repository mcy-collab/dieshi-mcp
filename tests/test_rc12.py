from pathlib import Path
import tempfile,unittest,os,sqlite3
from unittest.mock import patch
from contextlib import closing
from dieshi_trial.store import initialize,Store,SCHEMA,courses,postings,VERSION
from dieshi_trial.situations import bind
from dieshi_trial import context_demo as cd
from dieshi_trial.upgrade import upgrade
from dieshi_trial.budget import deliver

class Base(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.d=initialize(self.root/'a')

class Context(Base):
    def ask(self,q=0,**kw):
        q=cd.QUESTIONS[q] if isinstance(q,int) else q
        self.d.indexed=False
        value=self.d.recall(q,ref=cd.REF,**kw)
        self.d.indexed=True
        self.assertEqual(value,self.d.recall(q,ref=cd.REF,**kw))
        return value

    def empty(self,q,**kw):
        r=self.ask(q,**kw)
        self.assertFalse(r.get('facts') or r.get('references'),q)
        self.assertNotIn('交稿前',deliver(r)['block'])

    def active(self,how='once'):
        k=cd.make(self.d,how)
        self.d.manage('approve',k,2)
        return k

    def test_quantities(self):
        self.active('usual')
        for q in ('我赶工一般会收到几条汇报？','我赶工时汇报多少次？','我赶工的那三份汇报呢？',
                  '我赶工时上交了5份汇报吗？','我赶工。晚上的汇报呢？','我赶工时汇报多久？','我赶工时给几家汇报？'):
            self.empty(q)

    def test_change_conditions_and_reapprove(self):
        d=self.d
        k=cd.make(d)
        self.empty(0)
        d.manage('approve',k,2)
        self.assertEqual(self.ask()['references'][0]['on_day'],cd.DATE)
        self.assertTrue('只记载这一次' in deliver(self.ask())['block'])
        bind(d,k,3,'once','赶工','汇报','报价',cd.DATE)
        self.empty(3)
        d.manage('approve',k,4)
        self.empty(0)
        self.assertEqual(self.ask(3)['state'],'partial')
        self.assertRaises(ValueError,bind,d,k,5,'usual',*cd.ARGS)
        self.assertRaises(ValueError,bind,d,k,3,'once',*cd.ARGS,cd.DATE)

    def test_active_daily_tags_are_dropped(self):
        d=self.d
        k=d.add('交稿前先说结果。','原有标签',kind='owner')['id']
        d.manage('approve',k,1)
        self.assertEqual(self.ask('原有标签')['state'],'hit')
        bind(d,k,2,'once',*cd.ARGS,cd.DATE)
        d.manage('approve',k,3)
        self.empty('原有标签')
        self.empty('原有标签',literal=True)
        for q in range(10):
            if q not in (0,3):self.empty(q)
        self.assertEqual(self.ask(3)['references'][0]['id'],k)
        self.assertRaises(ValueError,d.teach,k,4,'公开捷径',True)
        self.assertRaises(ValueError,d.manage,'correct',k,4,'擅改')
        self.assertRaises(ValueError,d.paraphrase,k,4,'用语第一条|用语第二条','第三条反例')
        self.assertEqual(self.ask(3)['references'][0]['id'],k)

    def test_habit_is_separately_approved(self):
        first=self.active()
        self.empty(1)
        second=self.active('usual')
        self.empty(0)
        for i,k in ((1,second),(2,second),(3,first)):
            x=self.ask(i)
            self.assertEqual((x['facts'],x['decision'],x['references'][0]['id']),([], 'reference_only',k))
        self.d.manage('pause',second,3)
        self.empty(1)
        self.assertEqual(self.ask()['references'][0]['id'],first)
        self.d.manage('resume',second,4)
        self.assertEqual(self.ask(1)['references'][0]['rev'],5)
        self.d.manage('remove',second,5)
        self.empty(1)
        self.d.manage('remove',first,3)
        with self.d.tx() as c:
            for t in ('contexts','context_terms','cards','cues'):
                self.assertEqual(c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0],0)

    def test_time_and_guards(self):
        self.active()
        self.active('usual')
        for q in ['我明天赶工想怎么听汇报？','我上周赶工想怎么听汇报？','要是我赶工想怎么听汇报？',
                  '昨天和今天赶工时我怎么听汇报？','我上次和现在赶工听汇报？','我上次赶工通常怎么听汇报的？',
                  '我不想查赶工时怎么听汇报','我改了赶工听汇报的安排','赶工那天她想怎么听汇报呢？',
                  '我前天赶工想怎么听汇报？','我昨天赶工时想怎么听行程汇报？','我平时只说赶工时如何汇报？']:
            self.empty(q)
        self.assertEqual(self.ask('我2026-12-19赶工怎么听汇报？')['references'][0]['on_day'],cd.DATE)
        for m in ['lexical','classic']:self.empty(1,mode=m)
        self.empty(1,literal=True)

    def test_rejects_dependent_and_work(self):
        d=self.d
        k=d.add('一张独立卡片','文稿',kind='owner')['id']
        d.manage('approve',k,1)
        d.teach(k,2,'查看旧稿',True)
        self.assertRaises(ValueError,bind,d,k,2,'once',*cd.ARGS,cd.DATE)
        self.assertEqual(self.ask('查看旧稿')['state'],'hit')
        w=initialize(self.root/'work','work')
        k=w.add('试用原卡','原卡',kind='owner')['id']
        self.assertRaises(ValueError,bind,w,k,1,'usual',*cd.ARGS)
        self.assertEqual(w.cards()[0]['lane'],'daily')
        self.assertFalse(w.recall(cd.QUESTIONS[0]).get('references'))

    def test_overlap_and_validation(self):
        d=self.d
        k=d.add('另一条记录','摘要',kind='owner')['id']
        for xs in [('赶工','赶工','报价'),('赶工','进展',''),('赶工','进展','报价|报价')]:
            self.assertRaises(ValueError,bind,d,k,1,'usual',*xs)
        self.assertRaises(ValueError,bind,d,k,1,'once',*cd.ARGS,'2099-12-31')
        bind(d,k,1,'usual','工程任务','任务','汇报')
        d.manage('approve',k,2)
        self.empty('我平时做工程任务呢？')
        self.assertTrue(self.ask('平时我做工程任务怎么安排任务呢？')['references'])

    def test_conflicting_contexts(self):
        self.active('usual')
        k=self.d.add('另一条冲突约定。','其他',kind='owner')['id']
        bind(self.d,k,1,'usual',*cd.ARGS)
        self.d.manage('approve',k,2)
        self.assertEqual(self.ask(1)['state'],'weak')
        self.empty(1)

    def test_link_does_not_bypass(self):
        k=self.active()
        j=self.d.add('普通记录','赶工',kind='owner')['id']
        self.d.manage('approve',j,1)
        self.assertRaises(ValueError,self.d.link,j,2,k,3)
        self.empty(3)

class Copies(Base):
    def setUp(self):
        super().setUp()
        self.src=self.root/'src'
        self.src.mkdir(mode=0o700)
        self.path=self.src/'pilot.sqlite'
        self.path.touch(mode=0o600)
        self.dest=self.root/'next'
        with closing(sqlite3.connect(self.path)) as c:
            c.executescript(SCHEMA+courses.SCHEMA+postings.DDL)
            c.execute("INSERT INTO pilot VALUES('1.0.0-rc11','offline','private')")
            c.commit()
        self.before=self.path.read_bytes()

    def test_original_and_retry(self):
        r=upgrade(self.src,self.dest)
        self.assertEqual(r['version'],VERSION)
        self.assertEqual(Store(self.dest).owner,'offline')
        self.assertRaises(ValueError,upgrade,self.src,self.dest)
        self.assertEqual(self.before,self.path.read_bytes())

    def test_transaction_artifacts(self):
        for suffix in ('-wal','-shm','-journal'):
            f=Path(str(self.path)+suffix)
            f.touch()
            self.assertRaises(ValueError,upgrade,self.src,self.dest)
            self.assertFalse(self.dest.exists())
            f.unlink()
        self.assertEqual(self.before,self.path.read_bytes())

    def test_schema_mismatch_and_old_version(self):
        with closing(sqlite3.connect(self.path)) as c:
            c.execute("UPDATE pilot SET version='rc5'")
            c.commit()
            self.assertRaises(ValueError,upgrade,self.src,self.dest)
            c.execute("UPDATE pilot SET version='1.0.0-rc10'")
            c.execute('CREATE TABLE unknown(a)')
            c.commit()
            self.assertRaises(ValueError,upgrade,self.src,self.dest)
        self.assertFalse(self.dest.exists())

    def test_paths_and_damage(self):
        self.assertRaises(ValueError,upgrade,self.src,self.src/'inside')
        self.dest.mkdir()
        (self.dest/'keep').write_text('keep')
        self.assertRaises(ValueError,upgrade,self.src,self.dest)
        self.assertEqual((self.dest/'keep').read_text(),'keep')
        self.path.write_bytes(b'Not a database')
        self.assertRaises(sqlite3.DatabaseError,upgrade,self.src,self.root/'bad')
        self.assertFalse((self.root/'bad').exists())

    def test_failure_does_not_publish(self):
        for func in ['dieshi_trial.upgrade.postings.sync','dieshi_trial.upgrade.os.link']:
            with patch(func,side_effect=OSError('injected')):
                self.assertRaises(OSError,upgrade,self.src,self.dest)
            self.assertFalse(self.dest.exists())
            self.assertEqual(self.before,self.path.read_bytes())
        self.assertTrue(upgrade(self.src,self.dest)['created'])

    @unittest.skipUnless(os.name=='posix','POSIX')
    def test_symlink_and_permissions(self):
        alias=self.root/'link'
        alias.symlink_to(self.src,target_is_directory=True)
        self.assertRaises(ValueError,upgrade,alias,self.dest)
        self.path.chmod(0o644)
        self.assertRaises(ValueError,upgrade,self.src,self.dest)
        self.assertEqual(self.before,self.path.read_bytes())
