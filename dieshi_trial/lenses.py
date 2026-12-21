"""Owner-defined lenses on a single anchor. Intersection, never a personality inference."""
import re
from . import followup
from .logic import check,validate

def parse(text):
    if text=='':return []
    items=list(dict.fromkeys(t.strip() for t in re.split('[、,，+]',validate(text,130))))
    check(1<=len(items)<=8 and all(re.fullmatch(r'[一-鿿a-zA-Z0-9]{1,14}',t) for t in items),
          '每张卡最多八个视角，每个视角限一至十四个字母、数字或汉字')
    return items

def lookup(db,text,ref):
    if db.scope!='private':return dict(state='skip',facts=[])
    required=parse(text)
    if not required:return dict(state='miss',facts=[])
    with db.tx() as c:
        refs=[dict(r) for r in c.execute("""SELECT id,rev,note,origin,who,lenses,on_day,kind FROM cards
            WHERE lane='daily' AND status='active' AND topic!='tone' AND parent IS NULL
            AND kind!='report' AND lenses!='' AND (on_day='' OR on_day=?) ORDER BY id""",(ref,))
            if set(required).issubset(r['lenses'].split(','))]
        if followup.held(c, (r["id"] for r in refs)):return followup.hold()
    if not refs:return dict(state='miss',facts=[])
    if len(refs)>5:return dict(state='weak',decision='abstain',facts=[],hint='请多选一个视角以缩小范围。')
    return dict(state='partial',decision='reference_only',facts=[],references=refs,
                hint='视角由维护者标注。只核对原卡，不能据此推断人的性格或意愿。')

def demo(db):
    for text,who,lenses in [
        ('夜班回家，开门的声音会把猫吵醒。','self','身体,日常'),
        ('我把「到家了」写成「灯亮了」，这是我们约好的暗号。','us','语言,关系,日常'),
        ('每次商量去哪儿，我希望自己先选。','self','哲学,关系'),
        ('小机把两次晚归都记成了同一天。','agent','时间,数学'),
        ('我连续三晚写下关灯的时间，想看睡眠节律。','self','身体,时间,数学'),
        ('我们轮流选周末读的书，谁都可以改主意。','us','关系,哲学,日常')]:
        k=db.add(text,'样本',kind='owner',origin='虚构手记',who=who,lenses=lenses)['id']
        db.manage('approve',k,1)
    return db.cards()
