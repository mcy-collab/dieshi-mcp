"""Public development set. Labels for retrieval only, never fed to the engine."""
from tempfile import TemporaryDirectory
from pathlib import Path
from .store import initialize

CARDS=[
 ('我去修黄铜相机时，师傅把取件号写在蓝格收据背面。','物件甲'),
 ('蓝格收据没有丢，夹在那本植物图鉴里。','物件乙'),
 ('植物图鉴画了半页蕨类叶片。','物件丙'),
 ('那只白瓷风铃烧好后，我先试了棉绳。','工艺试样，试挂记录'),
 ('换成蜡线后，下雨也不容易松脱。','试挂记录，材料替换'),
 ('那只白瓷碗是在集市买的。','碗碟'),
 ('展厅字幕晃动只出现在预览模式，排查编号为Lumen27。','画面记录'),
 ('Lumen27 复测时发现，关闭自动对齐后仍然晃动。','复测结果'),
 ('Lumen270 的复测还没开始。','其他编号'),
 ('我给木版藏书票刻了一枚小小的三角章。','印刷记录'),
 ('把三角章用红纸包好，留给下次装订。','装订备忘'),
 ('山顶观星那晚，我在笔记页边画了一只小兔子。','山顶观星，第一册'),
 ('右边书架放着一本烘焙日记。','山顶观星，第二册'),
 ('古桥测绘结束，我们拿到一张银色船票。','桥梁课'),
 ('银色船票是另一个展览中装置的名字。','展览名'),
 ('潮池速写那本画册，我把它放回了长廊。','速写课'),
 ('下课后我在长廊等雨停。','院落'),
 ('我在工作间把那台老式打字机拆开了。','旧物拆修'),
]
CASES=[
 ('黄铜相机','帮我回顾一下修黄铜相机那件事。',[1,2],'第二张记录能帮助寻找收据。图鉴里的植物与取件无关。'),
 ('白瓷风铃','帮我梳理白瓷风铃的改动。',[4,5],'两张卡都有试挂记录标签，白瓷碗与风铃无关。'),
 ('展厅字幕','复盘展厅字幕晃动。',[7,8],'相同排查编号指向复测记录。末尾多一个零的是另一件事。'),
 ('木版藏书票','回顾木版藏书票。',[10,11],'三角章只有三个字，达不到第二轮正文匹配的门槛。'),
 ('银色船票','帮我回顾古桥测绘。',[14],'展览名与票据同名，实际指向不同事物。'),
 ('潮池速写','回顾一下潮池速写。',[16],'仅仅都在长廊，不足以说明同一次经历。'),
 ('近义改写','沿线找：机械键盘式的老式文字录入装置',[18],'表达不同，缺少相同的短语。需要再问一句。'),
 ('陌生题','帮我回顾陶笛排练。',[],'没有对应材料，应当保留未知。'),
 ('旧物拆修','沿线找：旧物拆修',[18],'精确标签也应当继续有效。'),
 ('过宽的标签','帮我回顾山顶观星。',[12],'第二册误标为观星，展示错误标签的影响。'),
]
def seed_field(db):
    for note,t in CARDS:
        a=db.add(note,t,kind='fixture')
        db.manage('approve',a['id'],1)

def evaluate():
    with TemporaryDirectory() as tmp:
        db=initialize(Path(tmp)/'trial')
        seed_field(db)
        rows=[]
        for title,q,wanted,why in CASES:
            row=dict(title=title,query=q,wanted=wanted,note=why)
            for mode in ('literal','extended'):
                r=db.recall(q,ref='2030-04-03',literal=mode=='literal')
                refs=r.get('references',r['facts'])
                ids={c['id'] for c in refs}
                row[mode]=dict(result=r,correct=sorted(ids.intersection(wanted)),
                               extra=sorted(ids.difference(wanted)),missed=sorted(set(wanted)-ids))
            rows.append(row)
        counts={m:{k:sum(len(r[m][k]) for r in rows) for k in ('correct','extra','missed')}
                for m in ('literal','extended')}
        # Keep post-feedback results separate from the untouched retrieval scores.
        db.separate(14,2,15,2)
        corrected=db.recall(CASES[4][1],ref='2030-04-03')
        db.separate(14,2,15,2,undo=True)
        restored=db.recall(CASES[4][1],ref='2030-04-03')
        return dict(cases=rows,counts=counts,notes=[n for n,_ in CARDS],
                    corrected=corrected,restored=restored)
