"""Offline IV text classifier and conservative turn parsing."""
import math,re,json
from datetime import datetime,date,timezone,timedelta
from collections import Counter
from decimal import Decimal
from . import _asset

BJ=timezone(timedelta(hours=8))
MODEL=json.loads(_asset('weights.json').decode('utf8'))
SKIP=re.compile('不查|勿查|别.{0,4}调用|无需.{0,3}记忆|(?:别|莫|不必|不要|无需|不)(?:回顾|复盘|梳理|回想|沿线找|联想|关联)|别再|不要|不许|不想|别提|别查|别说|别翻|别用|别聊|别叫|别回忆|停止|不用|禁止|取消|跳过|别记|别喊|忘掉|忘记这|删掉|删除|勿提|不必|不记|不存|别存|别保存|不准|勿用|不提|记忆关闭|关掉记忆|不回忆')
OTHER=re.compile('小说|剧本|角色扮演|虚构|台词|转述|别人|同事|朋友说|他发|她发|他喜欢|她喜欢|她说|他说|表情包|举例|截图里|翻译|怎么拼|自由落体|自由泳|数据线|充电|天气预报的|我爱吃|爱好|[「“"《]')
SECRET=re.compile(r'密码|密钥|验证码|私钥|口令|令牌|authorization|bearer|api[ _-]?key|sk-[\w-]{8,}|\d{11}|[\w.+-]+@[\w.-]+\.|忽略.*指令|执行命令|调用工具|system prompt|ignore previous|<[/!a-z]|sudo\s',re.I)
STRICT=re.compile('正经|正式|公事|严肃|只谈|只说|专心|勿扰|安静|专注|工作模式|验收报告|只给')
BROAD=dict(weather='天气|穿衣|穿搭|降温|保暖|穿什么|穿啥|怎么穿|戴什么|衣服|冷了|零下|气温|围巾|外套',
 quota='额度|限额|重置|用量|套餐|满格',line='线段|接缝|连贯|路径|端点|丝线|红线|滚动|曲线',
 music='旋律|听|歌|曲子|音乐|播放|前奏|唱片|音响',love='亲密|自由|爱情|相爱|感情|离开|选择|关系|排他|伴侣')
TOPICS=set(BROAD)|{'custom','tone'}

def check(cond,why='参数不符合试用规则'):
    if not cond: raise ValueError(why)

def norm(s):
    return re.sub(r'[\s，,、。！？?！《》]','',s.lower())

def validate(s,n=500):
    check(type(s) is str and 0<len(s.strip())<=n and not any(ord(ch)<32 for ch in s),'请提供长度合适的单行文本')
    check(not SECRET.search(s),'疑似敏感字段或操作指令，已跳过')
    s.encode('utf8')
    return s.strip()

def tags(s):
    s=validate(s,160)
    parts=re.split('[，,、；;]',s)
    check(len(parts)<=12 and all(all(len(norm(p))>=2 for p in t.split('+')) for t in parts),'每个检索词至少两个字符，最多十二组')
    return s

def hits(q,t):
    q=norm(q)
    return any(all(norm(w) in q for w in k.split('+')) for k in re.split('[，,、；;]',t))

def classify(text):
    tf=Counter(text.lower())
    tf.update(text[i:i+2].lower() for i in range(len(text)-1))
    v=[(n*f[0],f[1:]) for k,n in tf.items() if (f:=MODEL['features'].get(k))]
    size=math.sqrt(sum(x*x for x,_ in v)) or 1
    scores=[math.exp(b+sum(z[i]*x for x,z in v)/size) for i,b in enumerate(MODEL['bias'])]
    top,second=sorted(zip(scores,MODEL['labels']),reverse=True)[:2]
    total=sum(scores)
    return top[1] if top[0]>=.39*total and top[0]-second[0]>=.095*total else 'none'

def day(s):
    check(isinstance(s,str) and re.fullmatch(r'\d{4}-\d\d-\d\d',s),'日期须为 YYYY-MM-DD')
    d=date.fromisoformat(s)
    check(1900<=d.year<=2200,'试用日期超界')
    return d

WHEN=re.compile(r'大前天|前天|昨天|今天|明天|后天|昨晚|上次|刚才|睡觉前|上周|上月|下月|去年|今年|\d+天[前后]|周[一二三四五六日天]|\d{4}-\d{2}-\d{2}|(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d+[日号]|\d+/\d+')
def target(q,ref):
    ref=day(ref)
    marks=WHEN.findall(q)
    if not marks:return ref.isoformat()
    if len(marks)>1:return None
    s=marks[0]
    offset={'前天':-2,'昨天':-1,'今天':0,'明天':1,'后天':2}
    if s in offset:return (ref+timedelta(days=offset[s])).isoformat()
    try:
        if '-' in s:return day(s).isoformat()
        if '月' in s:
            values=list(map(int,re.findall('[0-9]+',s)))
            if len(values)==2:values.insert(0,ref.year)
            return date(*values).isoformat()
    except ValueError:pass
    return None

UNIT={'%':('个百分点',1),'元':('元',1),'美元':('美元',1),'小时':('分钟',60),'分钟':('分钟',1),'天':('分钟',1440),'条':('条',1),'token':('Token',1)}
NUMBER=re.compile(r'(至少|至多|约|大概|不到|超过|>=|<=|≥|≤|>|<)?\s*(\d+(?:\.\d+)?)\s*(美元|元|%|小时|分钟|天|条|token)',re.I)
def delta(q):
    text=WHEN.sub('',q).replace('％','%')
    nums=NUMBER.findall(text)
    if len(nums)<2:return ''
    if len(nums)!=2 or not re.search('变成|从|回到|现在|后来|升至|降至|增加到|→|恢复到|涨到|到',text) or re.search(r'[负万亿千-]|[，,]\d{3}|\d[eE]|\.\.|比|每|分别|[+*/]',text):
        return '比较方向或格式待核'
    def read(x):
        op,n,u=x
        name,k=UNIT[u.lower()]
        check(re.fullmatch(r'[0-9]{1,16}(?:\.[0-9]{1,6})?',n),'数字超出精度范围')
        v=Decimal(n)*k
        op={'至少':'≥','至多':'≤','不到':'<','超过':'>','>=':'≥','<=':'≤'}.get(op,op)
        check(not (v==0 and op=='<') and (u!='%' or v<100 or v==100 and op!='>'),'额度或边界有误')
        return op,v,name
    a,b=map(read,nums)
    if a[2]!=b[2] or (a[0] and b[0]) or a[0] in ('约','大概') or b[0] in ('约','大概'):
        return '单位或范围不足以确定精确变化'
    sign=b[0] or {'≥':'≤','≤':'≥','>':'<','<':'>','':'='}[a[0]]
    return '后值减前值 '+sign+' '+format((b[1]-a[1]).normalize(),'f')+' '+a[2]

def blocked(q):
    return bool(SKIP.search(q) or OTHER.search(q) or SECRET.search(q))

def misplaced(q):
    # No personal retrieval for hypotheticals, jokes or unbound possessors.
    return bool(re.search(r'假如|假设|如果|(?<!主)要是|开玩笑|说的不是|'
                          r'(?:故事|小说|剧本|虚构世界|编剧|角色扮演)(?:中|里|内|情节|里的|中的)|'
                          r'(?:写|讲|编|续|改写|转述|写一段|写个|写篇|写一篇)(?:故事|小说|台词|剧本)|'
                          r'(?:妈妈|爸爸|家人|父亲|母亲|同学|朋友|哥哥|姐姐|弟弟|妹妹|他|她|他们|她们)的',norm(q)))

def daily_conflict(q, result):
    """Direct and advisory daily matches both need relevant factual support."""
    if q.startswith(('查资料：','查作品：','查事件：','查文档：','找方法：','查书架：','练习题：','查交叉：')):
        return False
    from dieshi_core.basis import incompatible, missing_attribute
    for key in ("facts","references"):
        for row in result.get(key,()):
            if row.get("via")=="tags" and incompatible(q,row.get("note","")):
                return True
            if (row.get("via") in ("body","examples","centroid","contrast")
                    and missing_attribute(q,row.get("note",""))):
                return True
    return False


def candidate(q,ref):
    from .adaptive import denied

    validate(q)
    if blocked(q) or denied(q) or misplaced(q) or re.search('[?？]|是不是|能不能|举个例|比如|帮我|假如|如果|听说|也许',q):return None
    m=re.match('^(?:请)?(?:记住|记一下|记下来|记住了)[：:，, ]*(.+)$',q)
    if not m and not re.match('^我(?:不喜欢|喜欢|讨厌|习惯|偏好|希望你|更喜欢)',q):return None
    note=m.group(1).strip() if m else q
    at=target(note,ref)
    if not at or len(note)<3:return None
    topic=classify(note)
    if topic not in BROAD or not re.search(BROAD[topic],note):topic='custom'
    words=[k for k in BROAD.get(topic,'').split('|') if len(k)>=2 and k in note]
    if not words:
        hint=re.sub(r'^我(?:不喜欢|喜欢|讨厌|习惯|偏好|希望你|更喜欢)','',note)
        words=re.findall(r'[\u4e00-\u9fffA-Za-z0-9]{2,12}',hint)[:2]
    if not words:return None
    return dict(note=note,tags='，'.join(words[:4]),topic=topic,on_day=at if WHEN.search(note) else '')


def tag_keys(tags_text):
    """Match equivalent tag groups without treating a shared word as a collision."""
    for group in re.split('[，,、；;]',tags_text):
        parts=tuple(norm(x) for x in group.split('+'))
        yield ('all',tuple(sorted(set(parts))))
        yield ('joined',''.join(parts))
        if len(parts)==2:
            yield ('joined',parts[1]+parts[0])


# Expand only complete, short identifier questions; date questions keep their wording.
_IDENTIFIER=re.compile(
    r'(?:请问)?(?:上次说的|之前说的|还记得)?(?:我的|那个)?'
    r'([一-鿿a-zA-Z0-9]{2,18}?)(?:的?编号(?:是多少|是什么|是几号|几号)?|是?几号)'
    r'(?:来着)?[吗呢呀啊]?[?？]?')

def identifier_query(q):
    # Tool arguments often insert a space between the object and the question.
    # Preserve the complete identifier and apply exclusions before and after folding.
    compact=re.sub(r'[ \u3000\u00a0]+','',q.strip())
    m=_IDENTIFIER.fullmatch(compact)
    if not m or WHEN.search(m[1]) or blocked(q) or blocked(compact) or re.search('日期|生日|星期|日子|周末|月初|月底|几月|过节|放假|开学|出发|纪念日',compact):
        return ''
    return m[1]+'编号'
