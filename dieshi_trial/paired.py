"""Contrastive phrase pairs. Only an owner can connect examples to a source."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from . import adaptive,situations as sc
from .logic import check,validate,blocked,norm,STRICT,WHEN
from .rehearsal import TrialView
from .store import initialize,today
from .tutor import empty

# Split on discourse markers, not domain words. Never join across a split.
STOP=re.compile(r'平时|平常|习惯|一般|经常|通常|以前|上回|当时|那次|那天|喜欢|记得|'
                r'什么|怎么|怎样|时候|是否|为啥|为何|可以|应该|需要|关于|提到|'
                r'还会|总是|每次|会用|要用|常用|[我你吗呢呀啊嘛的了]')
def pieces(q):
    s=STOP.sub(' ',WHEN.sub(' ',q.lower()))
    return {u[i:j] for u in re.findall(r'[一-鿿a-z]+',s)
            for i in range(len(u)) for j in range(i+2,min(len(u),i+12)+1)}

def infer(sample):
    check(type(sample) is list and len(sample)==4,'需要两句正例和两句对照')
    a,b,c,d=map(pieces,sample)
    def one(kept,other):
        pool={w for w in a&b&kept if w not in other and
              w not in ('可能','还是','地方','最近','今天','明天','请问','有关','事情','那么','这个','那个')}
        maximal={w for w in pool if not any(w!=v and w in v for v in pool)}
        check(len(maximal)==1,'线索不唯一，请让每条对照只保留一个不同的共同短语')
        return maximal.pop()
    pair=sorted([one(c,d),one(d,c)])
    check(all(sc.different(norm(q),[pair[0]],[pair[1]]) for q in sample[:2]),
          '两段线索不能重叠')
    return pair

def source(db,c,key,rev,active=True):
    check(db.scope=='private' and (not active or db.encoder is None) and type(key) is int and type(rev) is int)
    row=db.get(c,key,rev)
    check(row['kind']=='owner' and row['lane']=='context' and
          (row['status']=='active' or (not active and row['status']=='paused')),
          '请选本人已核准的范围卡')
    return row

def bump(db,c,row,verb):
    key,rev=row['id'],row['rev']+1
    if row['status']=='active':sc.change(c,row,'approve')
    c.execute('UPDATE cards SET rev=? WHERE id=?',(rev,key))
    db.audit(c,verb,key,rev)
    return rev

def withdraw(db,key,rev,pid):
    check(type(pid) is int)
    with db.tx(True) as c:
        row=source(db,c,key,rev,False)
        check(c.execute('DELETE FROM paired WHERE card=? AND id=?',(key,pid)).rowcount==1,
              '词对已失效')
        return dict(id=key,rev=bump(db,c,row,'withdraw-pair-'+str(pid)),removed=pid)

def exercise(db,key,rev,lines,confirm=None,ref=None):
    """The fifth question is checked but never used to extract words."""
    check(type(lines) is list and len(lines)==5)
    for q in lines:
        validate(q,96)
        check(not (blocked(q) or STRICT.search(q) or adaptive.denied(q) or adaptive.shifted(q)
                   or sc.GUARD.search(norm(q)) or sc.QUANTITY.search(WHEN.sub('',q))
                   or re.search(r'[：:；;]|[。！!？?].+',q.strip())),
              '请使用本人单句，避免否定、数量、转述和指令')
    check(len(set(map(norm,lines)))==5,'五个问题需要不同')
    words=infer(lines[:4])
    if confirm is not None:
        check(type(confirm) is list and confirm==words,'请确认试跑中显示的原词对')
    ref=ref or today()
    with db.tx(True) as c:
        row=source(db,c,key,rev)
        check(c.execute('SELECT count(*) FROM paired WHERE card=?',(key,)).fetchone()[0]<12,
              '一张卡最多十二对')
        d=TrialView(db,c)
        def ask():return [d.recall(q,ref) for q in lines]
        before=ask()
        check(all(empty(r) for r in before),'请用五个原本都查不到的问句')
        c.execute('SAVEPOINT pairing')
        pid=c.execute('INSERT INTO paired(card,a,b) VALUES(?,?,?)',(key,*words)).lastrowid
        new=bump(d,c,row,'accept-pair-'+str(pid))
        after=ask()
        def correct(r):
            return (r.get('decision')=='reference_only' and not r.get('facts') and
                    [(a.get('id'),a.get('rev'),a.get('pair_id')) for a in r.get('references',[])]
                    ==[(key,new,pid)])
        passed=all(correct(after[i]) for i in (0,1,4)) and before[2:4]==after[2:4]
        applied=confirm is not None and passed
        if not applied:c.execute('ROLLBACK TO pairing')
        c.execute('RELEASE pairing')
        return dict(id=key,rev=new if applied else rev,words=words,passed=passed,applied=applied,
                    pair_id=pid if applied else None,states=[r['state'] for r in after])

SAMPLE=['我弹钢琴用什么打拍子？','我平时弹钢琴怎么打拍子？','我弹钢琴坐哪儿？',
        '我跳舞怎么打拍子？','打拍子这件事，我弹钢琴时怎么做？']
def demo():
    with TemporaryDirectory() as td:
        d=initialize(Path(td)/'demo')
        note='练琴前，我把节拍器调慢一点。'
        k=d.add(note,'琴房手记',kind='owner')['id']
        sc.bind(d,k,1,'usual','练琴','节拍器','比赛')
        d.manage('approve',k,2)
        qs=['我弹钢琴的时候习惯拿什么来打拍子？',SAMPLE[2],SAMPLE[3],
            '我上次弹钢琴怎么打拍子？','我练琴用的节拍器呢？','我弹钢琴用节拍器吗？']
        def take():return [d.recall(q) for q in qs]
        stages=[take()]
        trial=exercise(d,k,3,SAMPLE)
        stages.append(take())
        done=exercise(d,k,3,SAMPLE,trial['words'])
        check(done['applied'])
        stages.append(take())
        withdraw(d,k,done['rev'],done['pair_id'])
        stages.append(take())
        return dict(stages=stages,questions=qs,sample=SAMPLE,trial=trial,note=note)
