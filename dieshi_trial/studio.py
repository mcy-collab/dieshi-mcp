"""Reproducible, synthetic material for the offline reader."""
from .store import initialize
from pathlib import Path
from tempfile import TemporaryDirectory

QUESTION='结合我说过的事，梳理我对爱与自由的看法。'
CARDS=[
    ('夜班结束，我喜欢收到一句「到家了吗」。','报平安，晚归'),
    ('路线可以一起研究，去哪儿由我自己定。','决定权，出行'),
    ('写到一半，我会把手机调成静音，等写完再回。','个人空间，写作'),
    ('要是我提前约好了接站，车晚点时请再打一次电话。','主动联系，另有约定，接站'),
]
def seed_studio(db):
    ids=[]
    for note,tags in CARDS+[('今天的物理练习是自由落体。','物理练习，落体'),
                           ('路上放了一首老歌。','车载音乐，路上'),
                           ('更喜欢蓝色的车票。','另有约定，颜色')]:
        card=db.add(note,tags,kind='fixture')
        db.manage('approve',card['id'],1)
        ids.append(card['id'])
    return ids

def studio(all_cases=False):
    with TemporaryDirectory(prefix='dieshi-studio-') as tmp:
        db=initialize(Path(tmp)/'study')
        seed_studio(db)
        def query(literal=False):
            return db.recall(QUESTION,'2030-04-03',literal=literal)
        result=dict(question=QUESTION,literal=query(True),expanded=query())
        if all_cases:
            cases={}
            for mask in range(16):
                # Apply each switch to SQLite, then query through the public store.
                for i,card in enumerate(db.cards()[:4]):
                    enabled=bool(mask & (1<<i))
                    if enabled!=(card['status']=='active'):
                        db.manage('resume' if enabled else 'pause',card['id'],card['rev'])
                cases[str(mask)]=query()
            result.update(cards=CARDS,cases=cases)
        return result
