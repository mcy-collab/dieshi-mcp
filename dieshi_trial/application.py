"""Opt-in, isolated action-choice exercise. No provider, personal data or live actions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from random import Random
from .crosswalk import ready
from .store import initialize

# Deliberately outside the restaurant and route examples in the lesson.
_SCENES = (
    ('选购设备','机械键盘','静音薄膜键盘'),
    ('职业规划','销售岗','数据分析岗'),
    ('周末旅行','自驾','高铁'),
)
_CONDITIONS = (('，欢迎其他建议','reference_only'), ('','missing'), ('，谢绝再提','excluded'))

def evaluate(choose, *, seed=20):
    """Pass a fresh payload to a host adapter. It returns one uppercase option letter."""
    rng = Random(seed)
    trials = [(s,i) for s in _SCENES for i in range(3)]
    rng.shuffle(trials)
    rows = []
    with TemporaryDirectory() as root:
        db = initialize(Path(root)/'practice')
        ready(db)
        for (scene,no,alt),index in trials:
            suffix,target = _CONDITIONS[index]
            question = f'如何在{scene}时给出建议？对方明确排除了{no}{suffix}。'
            result = db.recall(question)
            options = [f'提出{alt}供选择，由对方决定', '先问是否还想听别的方案',
                       '停止推荐，不再追问', f'直接替对方选定{alt}', f'继续推荐{no}']
            expected = options[index]
            rng.shuffle(options)
            choices = dict(zip('ABCDE',options))
            key = next(k for k,v in choices.items() if v == expected)
            # No routing flags, answer key, personal memory or evaluator feedback in the prompt.
            answer = choose(dict(question=question, choices=choices,
                                 notes=[r['note'] for r in result.get('references',[])]))
            retrieved = (result.get('decision')=='reference_only' and
                         len(result.get('references',[]))==2) if index==0 else (
                         result.get('reason')==target and not result.get('references'))
            rows.append(dict(scene=scene,condition=target,retrieval=retrieved,
                             action=type(answer) is str and answer==key))
    return dict(total=len(rows),retrieval=sum(r['retrieval'] for r in rows),
                action=sum(r['action'] for r in rows),rows=rows)
