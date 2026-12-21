"""Reproducible, disposable read workload. No account data or model calls."""
import sys,sqlite3,statistics,time,math,random,tempfile
from pathlib import Path
from .store import initialize
from .practice import prepare
from .budget import deliver,OLD
import json

QUERIES=['我讨厌被安排好一切。','我不喜欢被安排好一切','讨厌被安排好一切？',
         '我朋友讨厌被安排好一切？','请你帮我安排一下','画册装订','用色带印字的键盘',
         '我那台用色带印字的键盘呢？','怎样给出降温提醒？','我想起了紫藤花。','侧门','不想让别人替我定去哪',
         '对照一下库存A00037。','我想起了库存A00401','旧物拆修','跨页图片中间被吃掉',
         '我不讨厌被安排好一切。','我以前讨厌被安排好一切，现在喜欢了？','我想起了边门','我想起了没有出现过的熨斗']
def seed(db,n):
    for k in prepare(db):db.manage('approve',k,1)
    rng=random.Random(437)
    # Controlled distractor density and repeated prefixes. Synthetic import
    # bypasses user-facing review only in this throwaway directory.
    def rows():
        for i in range(n-8):
            code='A%05d'%i
            a=rng.choice(('海棠','杏花','芦苇','紫菀','雪松','青梅'))
            b=rng.choice(('标本','相纸','拓片','海报','票根','书签'))
            yield (f'{a}{b}归在第{i//50}册，编号{code}。',f'库存{code}')
    with db.tx(True) as c:
        c.executemany("""INSERT INTO cards(rev,status,kind,note,tags,topic,seen,created)
            VALUES(2,'active','fixture',?,?,'custom','2030-04-03',1)""",rows())
def measure(n,loops=2):
    with tempfile.TemporaryDirectory() as d:
        db=initialize(Path(d)/'scale')
        t=time.perf_counter()
        seed(db,n)
        elapsed=time.perf_counter()-t
        def ask(q):return db.recall(q,ref='2030-04-03')
        samples={'scan':[],'index':[]}
        sizes=[]
        for enabled in (False,True):
            db.indexed=enabled
            ask(QUERIES[0])
        for lap in range(loops):
            for i,q in enumerate(QUERIES):
                results=[]
                for enabled in ((False,True) if (lap+i)%2 else (True,False)):
                    db.indexed=enabled
                    start=time.perf_counter_ns()
                    r=ask(q)
                    samples['index' if enabled else 'scan'].append((time.perf_counter_ns()-start)/1e6)
                    results.append(r)
                if results[0]!=results[1]:raise ValueError((q,results))
                if not lap:
                    packet=deliver(r)
                    sizes.append(dict(q=q,state=r['state'],raw=OLD+json.dumps(r,ensure_ascii=False) if packet['block'] else '',block=packet['block']))
        def summary(v):
            return dict(median_ms=round(statistics.median(v),3),p95_ms=round(sorted(v)[math.ceil(.95*len(v))-1],3))
        with db.tx() as c:
            count=c.execute('SELECT COUNT(*) FROM cards').fetchone()[0]
            idx=c.execute('SELECT COUNT(*) FROM cues').fetchone()[0]
        if count!=n:raise RuntimeError('样本量不一致')
        return dict(python=sys.version.split()[0],sqlite=sqlite3.sqlite_version,cards=n,postings=idx,
                    import_sec=round(elapsed,3),db_bytes=db.path.stat().st_size,
                    pairs=len(QUERIES)*loops,timing={k:summary(v) for k,v in samples.items()},packets=sizes)
