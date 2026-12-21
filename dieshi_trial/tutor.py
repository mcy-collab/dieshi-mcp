"""Local owner review only. Candidate words never enter regular retrieval."""
from pathlib import Path
from tempfile import TemporaryDirectory
from . import situations,adaptive
from .logic import norm,target,check,validate,blocked,WHEN,STRICT
from .store import initialize,today
from .rehearsal import TrialView

# Deliberately small, auditable and fallible. Ambiguous neighbours require review.
GROUPS=tuple(x.split() for x in (
    '开会 会议 例会 碰头 开个会 碰个头 早会',
    '记录 笔记 纪要 记下 做记录 记事 手记',
    '出海 坐船 轮渡 搭船 乘船 海上 船上 渡轮',
    '摄影 拍照 取景 按快门 拍的 拍摄 照相 拍片',
    '夜读 睡前 晚上看书 夜里看书 夜翻书 晚上读书',
    '亮度 开灯 灯光 多亮 光线 哪盏灯 调光',
    '下雨 雨天 落雨 暴雨 雨里 雨中',
    '回家 到家 回去 返家',
    '酒店 住宿 住哪 旅馆 落脚 住在',
    '出差 外地办公 旅行 出远门 出门在外',
    '聚会 聚餐 团建 饭局 聚餐会',
    '坐哪 选座 座位 坐在 选位置',
    '赶进度 赶工 赶时间 时间紧 赶稿 时间不够 掐着表',
    '汇报 进展 进度 结果 进度条 结论 大概',
    '散步 遛弯 出门走走 溜达 消食',
    '路线 怎么走 去哪 哪条街 哪条路',
    '校对 审稿 改稿 检查文稿 读初稿',
    '顺序 先看 先改 最先 下手',
    '夜班 加班 熬夜 忙到凌晨 值夜',
    '提醒 通知 消息 铃声 提示音',
    '打车 出租车 叫车 网约车',
    '行李 箱子 拉杆箱 行囊',
    '喝茶 泡茶 品茶 沏茶',
    '水温 几度 温度 冷热',
    '锻炼 运动 健身 晨练',
    '歌曲 音乐 歌单 曲子 听歌',
    '做饭 下厨 烧菜 做菜',
    '菜谱 食谱 菜单 做法',
    '写作 写稿 创作 写文章 动笔',
    '草稿 稿子 初稿 底稿',
    '备份 存档 存放 保存 留存',
    '读书 看书 阅读 翻书',
    '标注 划线 批注 摘录',
))

def neighbours(s):
    found={}
    for group in GROUPS:
        for word in group:
            if word in s:
                for original in group:
                    if original!=word:found.setdefault(original,set()).add(word)
    return found

def candidate(db,c,q,ref):
    if (q.startswith('查') or '：' in q or ':' in q or len(q)>96
        or adaptive.denied(q) or blocked(q) or STRICT.search(q)):return
    result=situations.lookup(c,q,ref,target(q,ref),db.indexed,neighbours)
    if result and 'id' in result and not c.execute(
            'SELECT 1 FROM paired WHERE card=?',(result['id'],)).fetchone():return result

def empty(r):
    return (r['state']=='miss' and not any(r.get(k) for k in
            ('facts','references','decision','tone','calculation','route')))

def suggest(db,q,ref=None):
    if db.scope!='private' or db.encoder is not None:return
    ref=ref or today()
    with db.tx() as c:
        if empty(TrialView(db,c).recall(q,ref)):
            return candidate(db,c,q,ref)

def examine(db,draft,q,positive,negative,apply=False,ref=None):
    check(db.scope=='private' and db.encoder is None and type(apply) is bool)
    check(type(draft) is dict and type(draft.get('id')) is int and type(draft.get('rev')) is int)
    questions=[q,positive,negative]
    for s in questions:
        validate(s,96)
        check(not blocked(s) and not adaptive.denied(s) and not STRICT.search(s)
              and not adaptive.shifted(s) and len(norm(s))>=4,'请用普通问句复测')
    check(len({norm(s) for s in questions})==3,'请另写两句不同的测试问题')
    ref=ref or today()
    with db.tx(True) as c:
        d=TrialView(db,c)
        before=[d.recall(x,ref) for x in questions]
        check(empty(before[0]) and draft==candidate(db,c,q,ref),'建议已经失效，请重新试问')
        key,rev=draft['id'],draft['rev']
        words=draft['scene']+draft['focus']
        check(all(w in norm(positive) for w in words) and any(w in norm(negative) for w in words),
              '新问法须含所有新词，易混句须含至少一个新词')
        old=c.execute('SELECT * FROM contexts WHERE card=?',(key,)).fetchone()
        c.execute('SAVEPOINT trial')
        def joined(name):return '|'.join([old[name]]+draft[name])
        situations.bind(d,key,rev,old['horizon'],joined('scene'),joined('focus'),old['avoid'],old['happened'])
        d.manage('approve',key,rev+1)
        after=[d.recall(x,ref) for x in questions]
        def matches(r):
            return (r['state']=='partial' and r.get('decision')=='reference_only'
                    and [(x.get('id'),x.get('rev'),x.get('horizon')) for x in r.get('references',[])]
                    ==[(key,rev+2,old['horizon'])])
        passed=(empty(before[1]) and empty(before[2]) and matches(after[0]) and
                matches(after[1]) and after[2]==before[2])
        applied=passed and apply
        if not applied:c.execute('ROLLBACK TO trial')
        c.execute('RELEASE trial')
        if applied:db.audit(c,'verified-vocabulary',key,rev+2)
        return dict(passed=passed,applied=applied,states=[r['state'] for r in after],
                    id=key,rev=rev+2 if applied else rev)

def demo():
    with TemporaryDirectory() as td:
        db=initialize(Path(td)/'gap')
        k=db.add('坐船时，我喜欢站在船尾拍浪花。','旅行册',kind='owner')['id']
        situations.bind(db,k,1,'usual','坐船','拍照','器材')
        db.manage('approve',k,2)
        qs=['我搭船喜欢朝哪里按快门？','我平时搭船去哪儿按快门？','我搭船喜欢读什么书？','我上次搭船在哪儿按快门？']
        def snapshot():
            return [db.recall(q) for q in qs]
        stages=[snapshot()]
        draft=suggest(db,qs[0])
        failed=examine(db,draft,*qs[:2],'我搭船时习惯怎么按快门？',True)
        trial=examine(db,draft,*qs[:3])
        stages.append(snapshot())
        done=examine(db,draft,*qs[:3],True)
        stages.append(snapshot())
        db.manage('pause',k,done['rev'])
        stages.append(snapshot())
        check(not failed['applied'] and trial['passed'] and done['applied'])
        return dict(stages=stages,draft=draft,questions=qs,trial=trial,failed=failed)
