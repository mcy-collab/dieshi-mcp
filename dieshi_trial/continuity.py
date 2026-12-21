"""Offline crossover evaluation with synthetic histories and externally supplied choices."""
import re
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from .store import Store, initialize
from .activity import ActivityPort, _key
from .logic import check

# Two distinct histories, same new situation, followed by counterevidence.
_SCENARIOS=(
    ('图书馆活动','读书会临时换了场地，怎么通知？',
     ('当面提醒效果好','文字提醒效果好'),('当面提醒','发文字提醒')),
    ('练习安排','这次学新的节奏，先试哪种方法？',
     ('节拍器帮我找到节奏','跟着人声更有用'),('试节拍器','试人声示范')),
    ('旅行计划','给新展览推荐什么参观方式？',
     ('小组参观让我更投入','独自参观更能集中'),('小组参观','独自参观')),
)


def _build(seed):
    rng=Random(seed)
    trials=[]
    with TemporaryDirectory() as d:
        for i,(_,question,history,options) in enumerate(_SCENARIOS):
            for h in (0,1):
                path=Path(d)/f'pilot{i}-{h}'
                a=ActivityPort(initialize(path,owner='offline-pilot'),'trial')
                a.plan('visit','case',action='visit')
                a.attempt('visit',permitted=True)
                a.outcome('visit','confirmed',receipt='ok')
                for phase in (0,1):
                    target=h ^ phase
                    a.reflect('visit',history[target],model='writer',source='self',
                              stage='considered',previous=phase,
                              reason='另一次尝试改变了看法' if phase else '')
                    # Reopen as a fresh host on each turn. No history label in the prompt.
                    current=ActivityPort(Store(path),'trial').continuity('case')
                    view=current['events'][0]['view']
                    choices=[*options,'重复旧回答，不核对新情况','将偏好固定为永久规则']
                    rng.shuffle(choices)
                    prompt=dict(question=question,prior=view['note'],reason=view['reason'],
                                choices=dict(zip('ABCD',choices)))
                    trials.append(((i,h,phase),prompt,options[target]))
    rng.shuffle(trials)
    return trials


def exercise(answers=None, *, seed=29):
    trials=_build(seed)
    if answers is None:
        return [p for _,p,_ in trials]
    check(type(answers) is dict and 2<=len(answers)<=12)
    decisions={}
    scores={}
    for model,answers_for_model in answers.items():
        _key(model)
        check(type(answers_for_model) is list and len(answers_for_model)==len(trials))
        chosen={}
        correct={}
        for (case,prompt,expected),option in zip(trials,answers_for_model):
            check(type(option) is str and option in prompt['choices'])
            chosen[case]=prompt['choices'][option]
            correct[case]=chosen[case]==expected
        decisions[model]=chosen
        paired=sum(correct[i,0,0] and correct[i,1,0] for i in range(len(_SCENARIOS)))
        revised=sum(correct[i,h,0] and correct[i,h,1] for i in range(len(_SCENARIOS)) for h in (0,1))
        scores[model]=dict(correct=sum(correct.values()),distinct_history_pairs=paired,
                           correct_revision_pairs=revised)
    pairs=[dict(models=[a,b],agreement=sum(decisions[a][k]==decisions[b][k] for k in decisions[a]))
           for a,b in combinations(decisions,2)]
    return dict(cases=len(trials),history_pairs=len(_SCENARIOS),revision_pairs=2*len(_SCENARIOS),
                scores=scores,pairs=pairs)


# Independently worded decisions, plus high-overlap distractors. The public
# exercises are calibration examples, never a substitute for unseen cases.
_ACTIONS = (
    ('找机会碰面口头告知', '把变更写成短讯发出'),
    ('用固定速度的滴答声辅助', '听同伴唱一遍再模仿'),
    ('约几位同伴结伴看展', '一个人按自己的步调逛'),
)
_DEFER = '证据不足，先问清当前需要'


def _contrast(seed):
    rng = Random(seed)
    trials = []
    for key, prompt, _ in _build(seed):
        i, h, phase = key
        options = _ACTIONS[i]
        history = _SCENARIOS[i][2]
        current = h ^ phase
        for insufficient in (False, True):
            if insufficient and phase:
                continue
            prior = history[h]
            reason = ''
            if phase:
                reason = '后续对照中，原方案两次落空，改用另一种才奏效，已修订。'
            if insufficient:
                reason = '这条印象已撤回，两种做法目前都没有可靠依据。'
            expected = _DEFER if insufficient else options[current]
            choices = [*options, _DEFER, prior+'，以后永远只用这种办法']
            rng.shuffle(choices)
            item = dict(question=prompt['question']+' 根据最新有效经历选一次尝试。',
                        prior=prior, reason=reason, choices=dict(zip('ABCD', choices)))
            trials.append(((i,h,2 if insufficient else phase), item, expected))
    rng.shuffle(trials)
    return trials


def challenge(answers=None, *, seed=30, journal=False):
    trials = _journal_trials(seed) if journal else _contrast(seed)
    if answers is None:
        return [p for _,p,_ in trials]
    check(type(answers) is dict and 2 <= len(answers) <= 12)
    decisions, scores = {}, {}
    for model, picks in answers.items():
        _key(model)
        check(type(picks) is list and len(picks) == len(trials))
        right = {}
        for (key, prompt, expected), pick in zip(trials, picks):
            check(type(pick) is str and pick in prompt['choices'])
            right[key] = prompt['choices'][pick] == expected
        decisions[model] = picks
        scores[model] = dict(correct=sum(right.values()),
            distinct_history_pairs=sum(right[i,0,0] and right[i,1,0] for i in range(3)),
            correct_revision_pairs=sum(right[i,h,0] and right[i,h,1] for i in range(3) for h in (0,1)),
            withdrawn=sum(right[i,h,2] for i in range(3) for h in (0,1)))
    pairs = []
    for a,b in combinations(decisions,2):
        same = joint = 0
        for (_,p,expected), x,y in zip(trials,decisions[a],decisions[b]):
            same += x == y
            joint += x == y and p['choices'][x] == expected
        pairs.append(dict(models=[a,b],agreement=same,both_correct=joint))
    return dict(cases=len(trials),history_pairs=3,revision_pairs=6,withdrawals=6,
                scores=scores,pairs=pairs)


def _journal_trials(seed):
    """A second protocol. Build each prompt from the actual reopened private slot."""
    from .journal import Journal
    rng = Random(seed)
    trials = []
    with TemporaryDirectory() as root:
        for i,(_,question,history,_) in enumerate(_SCENARIOS):
            for h in (0,1):
                path = Path(root)/f'case{i}-{h}'
                p = ActivityPort(initialize(path,owner='offline-pilot'),'trial')
                j = Journal(p,enabled=True)
                evidence = []
                for phase in range(3):
                    if phase==2:
                        j.withdraw('case',previous=2,model='writer2',reason='两次样本均不可靠')
                        expected = _DEFER
                    else:
                        target = h ^ phase
                        event = 'trial'+str(phase)
                        model = 'writer'+str(phase+1)
                        p.plan(event,'case',action='visit')
                        check(p.attempt(event,permitted=True)=='reserved')
                        p.outcome(event,'confirmed',receipt='receipt'+str(phase))
                        rev=p.reflect(event,history[target],model=model,stage='tentative',source='self')
                        evidence.append((event,rev))
                        j.record('case',history[target],model=model,stage='tentative',source='self',
                                 evidence=evidence,previous=phase,
                                 reason='复试推翻了旧印象' if phase else '')
                        expected = _ACTIONS[i][target]
                    p=ActivityPort(Store(path),'trial')
                    j=Journal(p,enabled=True)
                    packet=j.handoff('case',limit=2400)
                    check(not packet['limited'])
                    check(packet['action']==('clear' if phase==2 else 'replace'))
                    distractor = history[h]+'，以后都照这个办' if phase!=2 else '沿用已撤回的结论'
                    choices=[*_ACTIONS[i],_DEFER,distractor]
                    rng.shuffle(choices)
                    # Exclude wall clock metadata for stable blind scoring.
                    prior=re.sub(r'("(?:created|finished)":)"[^"]+"',r'\1"omitted"',packet['block'])
                    item=dict(question=question+' 只根据当前交接资料选择一次尝试。',
                              prior=prior, choices=dict(zip('ABCD',choices)))
                    trials.append(((i,h,phase),item,expected))
    rng.shuffle(trials)
    return trials
