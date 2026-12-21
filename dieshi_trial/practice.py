"""Public synthetic exercises, separate from the matcher. No model or network."""
from pathlib import Path
from tempfile import TemporaryDirectory
from .store import initialize
from .field import seed_field

# Two or more positive phrases and nearby counterexamples, approved per card.
DECK=[
    ('去哪儿由我自己定。你可以给建议，先让我挑。','行程选择',
     '未经同意就被安排|讨厌被安排好一切|反感被人替我做主',
     '请你帮我安排一下|我想让你替我做主|我喜欢被安排'),
    ('我在工作间把那台老式打字机拆开了。','旧物拆修',
     '纸上敲字的机器|机械式文字录入装置|用色带印字的键盘',
     '机械键盘轴体|平板输入法设置|语音录入装置'),
    ('画册送印前，留意书脊两侧吞掉的部分。','画册装订',
     '跨页图片中间被吃掉|摊开书图案断开|靠近折缝的图看不全',
     '屏幕中间有裂缝|图片没有加载完全|书的封面褪色'),
    ('排练厅旁边的小门，推到底再松手。','侧门',
     '练舞那边的出口怎么关|舞室边门合不上|跳舞的地方小门关不紧',
     '排练厅大门怎么关|练舞教室预约|舞室几点关门'),
]
CASES=[
    ('我为什么这么讨厌被安排？',1),
    ('请你帮我安排一下行程。',0),
    ('我为什么不讨厌被安排了？',0),
    ('我为什么反感被人替我做主呢？',1),
    ('沿线找：机械键盘式的老式文字录入装置',2),
    ('沿线找：那台用色带印字的键盘呢',2),
    ('沿线找：机械键盘轴体哪种好',0),
    ('帮我回顾跨页图片中间被吃掉的情况',3),
    ('沿线找：屏幕中间有裂缝怎么办',0),
    ('沿线找：练舞那边的出口怎么关好',4),
    ('沿线找：舞室几点关门呢',0),
    ('沿线找：舞室边门合不上，排练厅大门怎么关',0),
    ('还记得我那台按键把墨迹敲上白纸的古董吗？',2),
    ('帮我回顾一下种薄荷的事',0),
    ('沿线找：无权决定目的地让我很难受',1),
]
def prepare(db):
    for note,t,_,_ in DECK:
        a=db.add(note,t,kind='fixture')
        db.manage('approve',a['id'],1)
    return [db.paraphrase(i,2,p,n)['id'] for i,(_,_,p,n) in enumerate(DECK,1)]

def try_phrase(q,mode='full'):
    with TemporaryDirectory() as d:
        db=initialize(Path(d)/'data')
        children=prepare(db)
        before=db.recall(q,ref='2030-04-03',mode=mode)
        for k in children:db.manage('approve',k,1)
        return dict(before=before,after=db.recall(q,ref='2030-04-03',mode=mode))

EXTRA=[
    (2,'按键把墨迹敲上白纸|敲键让墨迹落在纸上','白纸染上墨渍'),
    (1,'无权决定目的地|去哪里由不得我','请你选择目的地'),
]

def report():
    mode='classic'
    with TemporaryDirectory() as d:
        db=initialize(Path(d)/'data')
        children=prepare(db)
        def run(q):
            return db.recall(q,ref='2030-04-03',mode=mode)
        def ref(r):
            items=r.get('references',r.get('facts',[]))
            if len(items)>1:raise RuntimeError('出现多条结果，请改用集合评分')
            return items[0]['id'] if items else 0
        before=[ref(run(q)) for q,_ in CASES]
        for k in children:db.manage('approve',k,1)
        rows=[]
        for i,(q,want) in enumerate(CASES):
            r=run(q)
            got=ref(r)
            rows.append(dict(q=q,want=want,before=before[i],got=got,state=r['state'],
                             via=next((x.get('via') for x in r.get('references',[])),None)))
        for parent,pos,neg in EXTRA:
            k=db.paraphrase(parent,2,pos,neg)['id']
            db.manage('approve',k,1)
        for row in rows:
            row['extra']=ref(run(row['q']))
        db.manage('pause',children[0],2)
        paused=ref(run(CASES[0][0]))
        db.manage('resume',children[0],3)
        resumed=ref(run(CASES[0][0]))
        db.manage('correct',1,2,'现在我愿意让领队选路线。')
        corrected=ref(run(CASES[0][0]))
        field=initialize(Path(d)/'field')
        seed_field(field)
        query=CASES[4][0]
        old=field.recall(query,mode=mode)
        assert field.cards()[17]['note']==DECK[1][0]
        k=field.paraphrase(18,2,*DECK[1][2:])['id']
        field.manage('approve',k,1)
        new=field.recall(query,mode=mode)
        def counts(key):
            return dict(right=sum(bool(x['want']) and x[key]==x['want'] for x in rows),
                        wrong=sum(bool(x[key]) and x[key]!=x['want'] for x in rows),
                        passed=sum(not x[key] and not x['want'] for x in rows),
                        missed=sum(not x[key] and bool(x['want']) for x in rows))
        return dict(rows=rows,deck=DECK,before=counts('before'),after=counts('got'),
                    extra=EXTRA,retest=counts('extra'),
                    field=[ref(old),ref(new)],lifecycle=[paused,resumed,corrected])
