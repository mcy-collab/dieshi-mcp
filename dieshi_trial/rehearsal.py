"""Owner-only, counterfactual recall with an uncommitted pending exercise."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from .store import Store,initialize,today
from .logic import check,validate,blocked
from .phrases import clean
from . import postings,adaptive

class TrialView(Store):
    """Private transaction view, never exported or reused across requests."""
    def __init__(self,source,c):
        self.scope=source.scope
        self.owner=source.owner
        self.connection=c
        self.indexed=source.indexed
        self.combine=source.combine

    @contextmanager
    def tx(self,write=False):
        yield self.connection
        if write:postings.sync(self.connection)

def test(db,key,rev,good,bad,commit=False):
    check(db.scope=='private' and db.encoder is None and type(commit) is bool,
          '只在未连接外部编码器的私人试用库开放')
    check(type(key) is int and type(rev) is int)
    for s in (good,bad):
        validate(s,110)
        check(not blocked(s) and not adaptive.denied(s) and len(clean(s))>=4,'请使用可独立判断的普通短句')
    with db.tx(True) as c:
        child=db.get(c,key,rev)
        check(child['kind']=='paraphrase' and child['status']=='pending','需要待核的换说法练习')
        target=child['parent']
        examples=child['positive'].split('|')+child['negative'].split('|')
        check(len({clean(s) for s in examples+[good,bad]})==len(examples)+2,'新题和正反例均须不同')
        d=TrialView(db,c)
        ref=today()
        def ask(q):
            a=d.recall(q,ref=ref)
            hits=a.get('references',a.get('facts',[]))
            return dict(state=a['state'],ids=[x.get('id') for x in hits],
                        matched=any(x.get('id')==target and (x.get('example_set')==key or
                                    any(item['id']==key for item in x.get('support',[]))) for x in hits))
        before=[ask(good),ask(bad)]
        c.execute('SAVEPOINT rehearsal')
        d.manage('approve',key,rev)
        after=[ask(good),ask(bad)]
        passed=(before[0]['state']=='miss' and not before[0]['ids'] and
                after[0]==dict(state='partial',ids=[target],matched=True) and
                before[1]['state'] in ('miss','hit','partial') and target not in before[1]['ids']
                and before[1]==after[1])
        applied=passed and commit
        if not applied:c.execute('ROLLBACK TO rehearsal')
        c.execute('RELEASE rehearsal')
        if applied:d.audit(c,'checked-release',key,rev+1)
        return dict(before=before,after=after,passed=passed,applied=applied,
                    status='active' if applied else 'pending',target=target)

POS='敲出一页信的古董|敲出纸质信件的机器'
NEG='印出一页信的打印机|拍出照片的古董'
GOOD='用手敲出信件的机器呢？'
BAD='那件拍出一张照片的古董呢？'
def demo():
    from .practice import prepare,CASES
    from .bench import CHECKS,RETURNS,ids
    with TemporaryDirectory() as td:
        db=initialize(Path(td)/'disposable')
        db.combine=False  # Freeze the RC10 comparison.
        for k in prepare(db):db.manage('approve',k,1)
        key=db.paraphrase(2,2,POS,NEG)['id']
        rejected=test(db,key,1,GOOD,'敲出一页信的机器呢？',True)
        check(not rejected['passed'])
        simulation=test(db,key,1,GOOD,BAD)
        check(simulation['passed'] and not simulation['applied'])
        questions=[CHECKS[-1][0],GOOD,BAD,'还记得那台能敲出一页信的旧家伙吗？']
        def capture(label):
            rows=[]
            for q in questions:
                a=db.recall(q)
                rows.append(dict(q=q,state=a['state'],ids=ids(a),notes=[x['note'] for x in a.get('references',[])]))
            scores=[ids(db.recall(q))==([i] if i else []) for q,i in RETURNS+CASES+CHECKS]
            return dict(label=label,rows=rows,correct=sum(scores),total=len(scores))
        stages=[capture('试跑已撤销')]
        accepted=test(db,key,1,GOOD,BAD,True)
        check(accepted['applied'])
        stages.append(capture('确认新联想'))
        db.manage('pause',key,2)
        stages.append(capture('暂停这组例句'))
        return dict(stages=stages,simulation=simulation,rejected=rejected,positive=POS,negative=NEG)
