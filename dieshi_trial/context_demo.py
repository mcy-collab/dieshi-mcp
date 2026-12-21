"""Replay only; the engine does not import these words."""
from tempfile import TemporaryDirectory
from pathlib import Path
from .store import initialize
from .situations import bind

DATE='2026-12-19'
REF='2026-12-20'
ARGS=('赶工|赶时间|时间紧|时间有限|赶进度','进展|汇报|进度|结果|交付情况','报价|预算|行程')
QUESTIONS=['还记得我赶时间时想怎么看进展吗？','我平时赶工想怎么听汇报？',
           '我今天赶时间，进度怎么说？','我昨天赶工时怎么听汇报的？',
           '我前天赶时间怎么听汇报的？','我平时想怎么听汇报？',
           '朋友赶工时喜欢怎么听汇报？','别查我赶工听汇报的事。','我赶时间，行程进展呢？',
           '我在掐着表忙，想怎么听个大概？']

def make(d,horizon='once'):
    n='交稿前的那晚，我说先讲结果，晚点再说细节。' if horizon=='once' else '时间紧的时候，我习惯先听交付结果，细节可以稍后补。'
    k=d.add(n,'交付节奏',kind='owner',who='self',origin='示例手记')['id']
    bind(d,k,1,horizon,*ARGS,DATE if horizon=='once' else '')
    return k

def demo():
    with TemporaryDirectory() as td:
        d=initialize(Path(td)/'replay')
        k=make(d)
        def run():return [d.recall(q,ref=REF) for q in QUESTIONS]
        stages=[run()]
        d.manage('approve',k,2)
        stages.append(run())
        j=make(d,'usual')
        d.manage('approve',j,2)
        stages.append(run())
        d.manage('pause',j,3)
        stages.append(run())
        return dict(stages=stages,questions=QUESTIONS,ref=REF,words=ARGS)
