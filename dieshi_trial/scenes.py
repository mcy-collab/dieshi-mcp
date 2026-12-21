"""Public examples. Only the replay imports this module."""
from pathlib import Path
from tempfile import TemporaryDirectory
from .store import initialize
from . import rehearsal,practice

OBJECTS=[
 (*practice.DECK[1],rehearsal.POS,rehearsal.NEG,[
   '还记得那台能敲出一页信的旧家伙吗？','那台古董敲了一封信，还记得吗？',
   '还记得那台装订信件的机器吗？','还记得那台一键一个铅字的老古董吗？']),
 ('阁楼的老式缝纫机是从旧货铺收来的。','阁楼物件',
  '脚踩踏板缝布|转轮带着针走','脚踏风琴|手织围巾',
  '缝衣料的梭芯|踏板缝出针脚','纸样裁剪|衣服熨平',
  ['还记得把布缝起来靠脚踩的东西吗？','邻居拿脚踩着缝布的那件呢？']),
 ('我把手摇留声机放在窗边了。','客厅布置',
  '摇柄播放唱片|摇动发条听音乐','摇椅靠垫|电子收音设备',
  '靠手转动唱片放歌|唱针落下播放老曲','车载音响|点歌台',
  ['放在圆片上唱老歌的玩意儿呢？','朋友家放在圆片上唱老歌的那件呢？'])
]

def demo():
    with TemporaryDirectory() as td:
        db=initialize(Path(td)/'display')
        items=[]
        for note,tag,pos,neg,more,other,questions in OBJECTS:
            k=db.add(note,tag,kind='owner')['id']
            db.manage('approve',k,1)
            for p,n in [(pos,neg),(more,other)]:
                ex=db.paraphrase(k,2,p,n)['id']
                db.manage('approve',ex,1)
            items.append((ex,questions,pos,more,neg,other))
        rows=[]
        for ex,qs,pos,more,neg,other in items:
            def capture():
                return [db.recall(q) for q in qs]
            db.combine=False
            before=capture()
            db.combine=True
            after=capture()
            db.manage('pause',ex,2)
            paused=capture()
            db.manage('resume',ex,3)
            for i,q in enumerate(qs):
                rows.append(dict(q=q,examples=[pos,more],contrast=[neg,other],
                                 stages=[v[i] for v in (before,after,paused)]))
        return rows
