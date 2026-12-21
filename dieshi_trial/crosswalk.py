"""Public development fixtures. Each cell runs a real Store lookup."""
import json
from . import _asset
from pathlib import Path
from tempfile import TemporaryDirectory
from .classroom import samples
from .courses import enroll,submit
from .store import initialize
from .budget import deliver

JOURNEYS=[
 ('地图','怎样让地图换了原点后仍对齐同一个点{cond}？','，只有平移','，还要旋转'),
 ('手写','如何在手写板移动原点后让下一笔原地接上{cond}？','，仅平移','，还会缩放'),
 ('星图','怎样在星图切换坐标系时让同一位置继续对齐{cond}？','，纯平移','，涉及投影'),
 ('裱画','怎样从画心宽算出装裱后的外框宽{cond}？','，两边等宽','，左右不同'),
 ('窗框','如何由窗框总宽倒推净宽{cond}？','，两侧一样宽','，只留一边'),
 ('相册','如何用相册内页宽确定成品宽{cond}？','，两侧等宽','，左宽右窄'),
 ('降温','怎样给出降温提醒？对方说过不喜欢围巾{cond}。','，还想听别的建议','，连提醒也谢绝了'),
 ('选书','如何推荐下一本书？对方明确拒绝了长篇推理作品{cond}。','，欢迎其他建议','，连推荐也拒绝了'),
 ('出游','怎样给出建议？对方明确排除了徒步{cond}。','，想听替代方案','，谢绝再提')]
def care():
    return json.loads(_asset('care.json'))

def ready(db):
    enroll(db,samples())
    children=[]
    for i in range(2):
        parent=i+1
        db.manage('approve',parent,1)
        if i==0:
            sub=submit(db,parent,2,1,'24|-5','只平移时，先换成共同坐标，再减去新原点。','接缝+坐标','怎样换算接缝坐标','书的尺寸')
            db.assess(sub['id'],1,'接缝处的坐标','印刷方法')
        else:
            sub=submit(db,parent,2,1,'216|297','两边留量相同，外侧尺寸等于内侧加两份留量，反过来就减两份。','印刷+留边','印刷如何留边','画布形状')
            db.assess(sub['id'],1,'印刷的留边方法','尺寸换算')
        db.manage('approve',sub['id'],1)
        children.append(sub['id'])
    k=enroll(db,care())[0]['id']
    db.manage('approve',k,1)
    sub=submit(db,k,2,1,'A|B','先看对方还愿不愿听。愿意再换个选项，已经谢绝就到此为止。','拒绝+意愿','拒绝后怎样判断意愿','天气如何')
    db.assess(sub['id'],1,'拒绝之后如何确认意愿','图片颜色')
    db.manage('approve',sub['id'],1)
    children.append(sub['id'])
    return children

def run():
    with TemporaryDirectory() as d:
        db=initialize(Path(d)/'profile')
        children=ready(db)
        cases=[]
        for i,(name,pattern,good,bad) in enumerate(JOURNEYS):
            variants=[]
            for condition,expected in [(good,'reference'),('','missing'),(bad,'excluded')]:
                q=pattern.format(cond=condition)
                baseline=db.recall(q,mode='lexical')
                r=db.recall(q)
                actual=r.get('reason') or ('reference' if r.get('references') else r['state'])
                keys=[x['id'] for x in r.get('references',[])]
                idx=i//3
                want=[[1,2,5][idx],children[idx]] if expected=='reference' else []
                passed=(actual==expected and keys==want and not r['facts'] and r.get('route')=='transfer')
                variants.append(dict(query=q,expected=expected,passed=passed,actual=actual,
                    prior=baseline['state'],result=r,bytes=deliver(r,8192)['units']))
            cases.append(dict(name=name,variants=variants))
        db.feedback(children[0],2,False,'演练停用')
        for case in cases:
            for v in case['variants']:
                later=db.recall(v['query'])
                v['after']=later['state']
                v['same']=later==v['result']
            case['later']=case['variants'][0]['after']
        return cases
