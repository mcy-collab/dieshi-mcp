"""Reproducible, scripted student. No evaluation of real model skills."""
import json,re
from . import _asset
from pathlib import Path
from tempfile import TemporaryDirectory
from .store import initialize
from .courses import enroll,rehearse

def samples():
    return json.loads(_asset('examples.json'))

def student(prompt):
    # The first attempt deliberately drops offsets. The second applies
    # translations to two different unseen coordinates, scripted for this demo.
    numbers=[list(map(int,re.findall('[0-9]+',q))) for q in prompt['questions']]
    if prompt['retry']:
        values=[a+c-b for a,b,c in numbers]
        note='把旧终点换成页面位置，再减去新画布原点，负数也保留。'
    else:
        values=[b for a,b,c in numbers]
        note='直接沿用原来的局部终点。'
    return dict(note=note,tags='接缝+坐标',positive='接缝处怎样换算坐标',negative='纸张的尺寸怎么算',
                answers='|'.join(map(str,values)))

def demo():
    with TemporaryDirectory() as d:
        db=initialize(Path(d)/'lesson')
        info=samples()
        key=enroll(db,info)[0]['id']
        q='怎样让红线跨屏继续画？'
        new='如何确定接缝处的坐标？'
        initial=db.recall(q)
        db.manage('approve',key,1)
        source=db.recall(q)
        questions=[]
        def record(p):
            ans=student(p)
            questions.append(dict(prompts=p['questions'],answers=ans['answers'],note=ans['note']))
            return ans
        result=rehearse(db,'红线跨屏',record)
        k=result['id']
        pending=db.recall(new)
        db.assess(k,1,'不同画布的接缝坐标','文本排版')
        db.manage('approve',k,1)
        passed=db.recall(new)
        db.feedback(k,2,False,'应用场景包含缩放，不能沿用平移方法。')
        after=db.recall(new)
        fresh=db.recall('练习题：红线跨屏')
        return dict(question=q,next_question=new,initial=initial,source=source,rounds=questions,
                    result=result,pending=pending,passed=passed,after=after,next_round=fresh['round'])
