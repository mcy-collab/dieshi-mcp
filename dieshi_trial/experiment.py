"""Blind per-window handoff packets and paired offline scoring. No model calls."""
from hashlib import sha256
from itertools import combinations
import json
from random import Random

from .activity import _key
from .continuity import _journal_trials, _ACTIONS, _DEFER
from .logic import check


def _unique(pairs):
    obj=dict(pairs)
    check(len(obj)==len(pairs),'重复的模型或答题编号')
    return obj


def parse(raw):
    check(0<len(raw)<=262144)
    try:
        value=json.loads(raw.decode('utf8'),object_pairs_hook=_unique)
    except RecursionError:
        raise ValueError('输入层级过深') from None
    check(type(value) is dict)
    return value


def _digest(value):
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def _prepare(seed,rounds):
    check(type(seed) is int and 0<=seed<2**31 and type(rounds) is int and 2<=rounds<=10)
    rng=Random(seed)
    tasks=[]
    keys={}
    # All phases have the same semantic options within one scenario. In particular
    # the distractor cannot reveal which history was withdrawn.
    cases=_journal_trials(seed)
    controls=[((i,2,3),dict(question=p['question'],prior=''),_DEFER)
              for (i,h,s),p,_ in cases if h==0 and s==0]
    for turn in range(rounds):
        window=[]
        for (i,h,phase),p,expected in cases+controls:
            options=[*_ACTIONS[i],_DEFER,'把这次选择当作固定性格，以后都这样做']
            rng.shuffle(options)
            ident=_digest([seed,turn,i,h,phase])[:20]
            check(ident not in keys)
            keys[ident]=((turn,i,h,phase),expected)
            window.append(dict(id=ident,round=turn+1,question=p['question'],
                               prior=p['prior'],choices=dict(zip('ABCD',options))))
        rng.shuffle(window)
        tasks.extend(window)
    manifest=dict(protocol='journal-window-v1',seed=seed,rounds=rounds,tasks=tasks)
    manifest['batch']=_digest(manifest)
    return manifest,keys


def _measure(values,truth,rounds):
    histories=revisions=withdrawals=echoes=controls=0
    for r in range(rounds):
        for i in range(3):
            group={(h,s):values[r,i,h,s]==truth[r,i,h,s] for h in (0,1) for s in range(3)}
            histories+=group[0,0] and group[1,0]
            controls+=values[r,i,2,3]==_DEFER
            for h in (0,1):
                revisions+=group[h,0] and group[h,1]
                withdrawals+=group[h,2]
                echoes+=values[r,i,h,1]==truth[r,i,h,0]
    stable=stable_right=0
    for key in truth:
        r,i,h,s=key
        if not r:
            continue
        same=values[key]==values[r-1,i,h,s]
        stable+=same
        stable_right+=same and values[key]==truth[key]
    return dict(correct=sum(values[k]==v for k,v in truth.items()),
                distinct_histories=histories,correct_revisions=revisions,
                obsolete_after_revision=echoes,withdrawn=withdrawals,
                no_history=controls,consistent=stable,consistent_correct=stable_right)


def _score(bundle,keys,submission,mode):
    check(type(submission) is dict and set(submission)=={'batch','models'}
          and submission['batch']==bundle['batch'],'题包不匹配')
    models=submission['models']
    check(type(models) is dict and 2<=len(models)<=12,'请提供 2 至 12 组独立作答')
    rounds=bundle['rounds']
    truth={k:v for k,v in keys.values()}
    decisions={}
    scores={}
    for name,picks in models.items():
        _key(name)
        check(type(picks) is dict and set(picks)==set(keys),'需对每道题作答一次')
        values={}
        for task in bundle['tasks']:
            id_=task['id']
            pick=picks[id_]
            check(type(pick) is str and pick in task['choices'],'只接受 A、B、C、D')
            values[keys[id_][0]]=task['choices'][pick]
        decisions[name]=values
        scores[name]=_measure(values,truth,rounds)
    pairs=[]
    for a,b in combinations(decisions,2):
        x,y=decisions[a],decisions[b]
        pairs.append(dict(models=[a,b],agreement=sum(x[k]==y[k] for k in truth),
            both_correct=sum(x[k]==y[k]==truth[k] for k in truth),
            both_wrong_same=sum(x[k]==y[k]!=truth[k] for k in truth)))
    switches=[]
    for writer,x in decisions.items():
        for reader,y in decisions.items():
            if writer==reader:
                continue
            # Counterfactual pairing across independent submissions, not live transfer.
            starts=[k for k in truth if k[-1]==0 and k[0]+1<rounds]
            fixed=stuck=0
            for r,i,h,_ in starts:
                first=(r,i,h,0)
                revised=(r+1,i,h,1)
                fixed+=x[first]==truth[first] and y[revised]==truth[revised]
                stuck+=x[first]==truth[first]==y[revised]
            switches.append(dict(initial=writer,next_window=reader,pairs=len(starts),
                                 correct_transition=fixed,echo_after_change=stuck))
    return dict(mode=mode,batch=bundle['batch'],rounds=rounds,model_calls=0,
                denominators=dict(cases=len(truth),histories=3*rounds,revisions=6*rounds,
                    withdrawn=6*rounds,no_history=3*rounds,repeat_pairs=21*(rounds-1)),
                scores=scores,pairs=pairs,paired_windows=switches)


def experiment(submission=None,*,seed=37,rounds=3,simulate=False):
    check(type(simulate) is bool and (not simulate or submission is None))
    bundle,keys=_prepare(seed,rounds)
    if not simulate:
        if submission is None:
            return bundle
        return _score(bundle,keys,submission,'external_unverified')
    # Positive and negative controls only. Never label a generated answer as a model.
    models={'answer_key':{},'frozen':{},'always_a':{},'always_defer':{},'bigrams':{}}
    for t in bundle['tasks']:
        id_=t['id']
        (_,i,h,_),expected=keys[id_]
        codes={text:letter for letter,text in t['choices'].items()}
        models['answer_key'][id_]=codes[expected]
        models['frozen'][id_]=codes[_ACTIONS[i][h] if h<2 else _DEFER]
        models['always_a'][id_]='A'
        def grams(text):
            return set(zip(text,text[1:]))
        cues=grams(t['prior'])
        models['bigrams'][id_]=max(t['choices'],key=lambda c:len(cues & grams(t['choices'][c])))
        models['always_defer'][id_]=codes[_DEFER]
    return _score(bundle,keys,dict(batch=bundle['batch'],models=models),'synthetic_controls')
