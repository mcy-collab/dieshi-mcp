"""Public development probes, with independent lexical and concept switches."""
from tempfile import TemporaryDirectory
from pathlib import Path
from .store import initialize
from .practice import prepare,CASES,DECK
from .fixture import seed
from .lenses import demo as cards_for_demo
from .budget import deliver,meter,totals

RETURNS=[
 ('换句话找：我拆的那台老式打字机',2),
 ('换句话找：书脊两边的图被切掉',3),
 ('换句话找：用色带打字的那台机器',2),
 ('换句话找：不想让别人替我定去哪',1),
 ('我那台用色带印字的键盘呢？',2),
 ('跨页图片中间被吃掉是怎么回事？',3)]
CHECKS=[
 ('不想让别人替我定去哪',1),('不想让你查记忆',0),
 ('我不想让别人替我定去哪，别翻记录',0),
 ('我那台机械键盘轴体哪种好？',0),
 ('帮我安排一下行程',0),('我不反感被人替我做主了',0),
 ('屏幕中间有裂缝是怎么回事？',0),('舞蹈教室大门呢？',0),
 ('我那台打印机的墨盒呢？',0),('书架两边的图案呢？',0),
 ('请你帮我选一下去哪儿？',0),('想起来我那本书中缝裁掉插画了吗？',3),
 ('还记得字锤撞在纸上的声音吗？',2),
 ('我写作时不回微信的事呢？',0),
 ('窗台上那盆薄荷还活着吗？',0),
 ('想起那台敲出一页信的古董了吗？',2)]
def ids(r):
    return [x['id'] for x in r.get('references',r.get('facts',[]))]

def bench():
    with TemporaryDirectory() as d:
        db=initialize(Path(d)/'lesson')
        for k in prepare(db):db.manage('approve',k,1)
        batches={}
        for name,cases in [('reported',RETURNS),('prior',CASES),('challenge',CHECKS)]:
            rows=[]
            for q,w in cases:
                row=dict(q=q,want=[w] if w else [])
                for mode in ('classic','lexical','full'):
                    reply=db.recall(q,ref='2030-04-03',mode=mode)
                    cards=reply.get('references',reply['facts'])
                    row[mode]=ids(reply)
                    if mode=='full':
                        row['via']=[c.get('via') for c in cards]
                        row['state']=reply['state']
                        row['notes']=[c['note'] for c in cards]
                        if name=='prior':meter(db,deliver(reply))
                rows.append(row)
            batches[name]=rows
        demo=initialize(Path(d)/'demo')
        seed(demo)
        visible=None
        turns=[]
        for i,q in enumerate(('红线','红线再试试','继续修红线','红线','红线','红线','红线','红线')):
            if i==3:visible=None
            if i==4:demo.manage('correct',3,2,'线条接续前先核对末端的实际坐标。')
            if i==6:demo.manage('pause',3,3)
            if i==7:demo.manage('resume',3,4)
            r=demo.recall(q,ref='2030-04-03')
            p=deliver(r,100 if i==5 else 1200,visible)
            turns.append(dict(q=q,**{k:v for k,v in p.items() if k not in ('block','append')}))
            visible=p['block']
        practice=initialize(Path(d)/'revision')
        k=prepare(practice)[1]
        revisions=[]
        for name,op,rev,why in [('待核',None,0,'你的确认之前，练习只留在队列里。'),
                                ('确认','approve',1,'两种以上正例和提问指向同一类意思。'),
                                ('暂停','pause',2,'原卡还在，这组问法不再参与检索。'),
                                ('恢复','resume',3,'原卡没有改动，这组问法重新生效。'),
                                ('改原卡','correct',2,'原卡已改，旧例句随旧版本失效。')]:
            if op=='correct':practice.manage(op,2,rev,'我拆开的是一台收音机。','收音机')
            elif op:practice.manage(op,k,rev)
            found=ids(practice.recall(RETURNS[2][0]))
            parent=practice.cards()[1]
            revisions.append(dict(name=name,why=why,note=parent['note'],positive=DECK[1][2],negative=DECK[1][3],found=bool(found)))
        return dict(lenses=cards_for_demo(initialize(Path(d)/"cross")),batches=batches,prior_meter=totals(db),turns=turns,
                    revision=revisions,cards=[c[0] for c in DECK])


def holdout(cases):
    """External synthetic cases for the public DECK. Return counts, never input."""
    from .logic import check, validate
    check(type(cases) is list and 1 <= len(cases) <= 500)
    for case in cases:
        check(type(case) is list and len(case) == 2)
        q, expected = case
        check(type(q) is str and type(expected) is int and 0 <= expected <= len(DECK))
        validate(q, 120)
    scores = {}
    with TemporaryDirectory() as d:
        db = initialize(Path(d)/'lesson')
        for k in prepare(db):
            db.manage('approve', k, 1)
        for mode in ('classic', 'lexical', 'full'):
            count = dict(correct=0, missed=0, unexpected=0)
            for q, expected in cases:
                got = ids(db.recall(q, ref='2030-04-03', mode=mode))
                if got == ([expected] if expected else []):
                    count['correct'] += 1
                elif got:
                    count['unexpected'] += 1
                else:
                    count['missed'] += 1
            scores[mode] = count
    return dict(total=len(cases), modes=scores)
