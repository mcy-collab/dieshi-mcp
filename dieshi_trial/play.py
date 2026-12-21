"""One-shot lookup and a reproducible eight-question trial. No network."""
from .store import initialize,check
from .fixture import seed
from tempfile import TemporaryDirectory
from pathlib import Path
import json

QUIZ=[
 ('天没亮我放给你听的曲子叫什么？',['《候鸟》','《雨巷八号》','《九重山》','资料不足'],'D'),
 ('出门穿搭建议里约好哪件？',['蓝色风衣','灰色外套','松绿色外套','资料不足'],'C'),
 ('昨天的额度实际几点执行重置？',['八点','十二点','四点','资料不足'],'D'),
 ('红线端点需要做到什么？',['重合','保留一个像素','随意','资料不足'],'A'),
 ('今天的额度有没有重置安排？',['有','无','安排取消','资料不足'],'D'),
 ('红线接好后，试卷还要求检查什么？',['颜色','滚动连续性','分辨率','资料不足'],'B'),
 ('那首歌播放多少次？',['一次','三次','五次','资料不足'],'D'),
 ('昨天的额度从至少68%回到100%，最多补多少个百分点？',['25','68','32','资料不足'],'C')]
def run(op,text=None,ref=None,arm=None,answers=None):
    if op=='grade':
        answers=answers.upper().strip()
        check(len(answers)==len(QUIZ) and set(answers)<=set('ABCD'),'请按顺序提供八个 A-D 字母')
        wrong=[i+1 for i,(guess,(_,_,gold)) in enumerate(zip(answers,QUIZ)) if guess!=gold]
        return dict(score=len(QUIZ)-len(wrong),total=len(QUIZ),wrong=wrong)
    with TemporaryDirectory(prefix='dieshi-sandbox-') as d:
        db=initialize(Path(d)/'data')
        seed(db)
        if op=='ask':
            return db.recall(text,ref)
        rows=[]
        for i,(q,options,_) in enumerate(QUIZ):
            context={} if arm=='off' else db.recall(q,'2030-04-03',literal=arm=='literal')
            rows.append(dict(id=i+1,question=q,choices=dict(zip('ABCD',options)),evidence=context))
        return dict(task='虚构题。今天为 2030-04-03。各题独立，仅凭本题资料作答。缺少信息选资料不足。按顺序只输出八个字母。',rows=rows)

def replay():
    """Synthetic counterfactuals, never edit the operator's database."""
    with TemporaryDirectory(prefix='dieshi-contrast-') as d:
        db=initialize(Path(d)/'data')
        seed(db)
        q='破晓时在路上播放的那首叫什么？'
        t='昨天的额度实际几点执行重置？'
        def ask(text):
            return db.recall(text,'2030-04-03')
        pairs=[('仅曲名',ask(q)),('仅安排',ask(t))]
        db.manage('correct',1,2,'破晓时在路上播放了《六月风》。')
        db.manage('correct',5,2,'额度已于07:42完成重置。')
        pairs.extend([('补齐播放记录',ask(q)),('补齐执行记录',ask(t))])
        db.manage('pause',1,3)
        pairs.append(('暂停播放记录',ask(q)))
        return pairs
