"""Opt-in local matching on approved contrasts. Never a source of established facts.

The host binds a known, in-process encoder or a pinned offline system helper.
A miss or veto is final. Input is transient and never stored here.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
from dieshi_core.extensions import Manifest
from dieshi_core.basis import missing_attribute
from dieshi_core.ledger import require, fold, suppressed, project, matching, filter_old

SEMANTIC=Manifest("dieshi.contrast","1.0.0","换个说法",
    "只在本机比较经本人核准的正反例，结果仅作参考。","read","private",
    ("current.query.read","library.approved-examples.read","device.vectors.run"),
    "compare-examples",("query",))

VETO=re.compile(r"代我|帮我选|替我挑|请你|帮我安排|你来定|交给你|请安排|帮我订|帮我买|帮我写|发给|"
                r"不喜欢|我不|不反感|不介意|不讨厌|不再|并非|从不|无所谓|没那么|不是|爱上了|"
                r"他为什么|她为什么|谁说|听说|他人|朋友的|她的|他的|有人说|据说|编一个|举个例|"
                r"口令|写入|权限|私有|删除|移除|换了|已改|过期|前天|昨天|去年|明天|今天|"
                r"查作品|查资料|查事件|查书架|查交叉|练习题|查文档|找方法|凭据|仅查|只查|排除|跳过")
SIGNAL=re.compile(r"还记得|记得|回顾|以前|之前|先前|上回|上次|当时|原来|来着|"
                  r"我为什|为什么我|想起|我那|那台|那部|说过|那件|沿线找|哪次|怎么才能|为什么每次|"
                  r"让我.{0,6}(?:主意|做主|自己|选择)|我自己.{0,4}(?:选|决定|定)|那.{0,12}怎么")
STOP=frozenset("了在吗我你她他是谁那这上次回之就有个台为什么过来着去的是怎么好能不能前才呢哪也得让给把都一些无说吧记想要从做看还多少又合新当用时候以前")


def _anchor(query,row):
    """A high embedding score is never sufficient on its own."""
    # Do not let a similar object in a different room, venue or direction
    # stand in for the one that was actually described.
    indexed=fold(row["note"]+row["tags"]+row["positive"])
    for location in re.findall(r"([一-鿿]{1,3})(?:室|厅|房|馆|站|店|院|园|场)",query):
        anchors=set(location)-STOP
        if anchors and anchors.isdisjoint(indexed):
            return False
    for pair in ("左右","东西","南北","前后","里外"):
        if any(a+"侧" in query and b+"侧" in indexed and a+"侧" not in indexed
               for a,b in (pair,pair[::-1])):
            return False
    terms=set(fold(query))-STOP
    own=set(fold(row["note"]+row["tags"]))-STOP
    positive=set(fold(row["positive"]))-STOP
    negative=set(fold(row["negative"]))-STOP
    shared=terms & (positive|own)
    if len(shared)<2 or not (shared-negative):
        return False
    return bool((shared & own)-negative or len(shared & own)>=2 or
                (len(shared-negative)>=3 and not (shared & negative)))


def _unit(values):
    require(type(values) in (tuple,list) and 2<=len(values)<=4096)
    require(all(type(v) in (int,float) and math.isfinite(v) for v in values))
    norm=math.sqrt(sum(v*v for v in values))
    require(math.isfinite(norm) and norm>1e-10)
    return [v/norm for v in values]


def _vote(vectors,start,negative,end):
    # Local centering reduces the very high baseline similarity of unrelated
    # utterances in the built-in Chinese sentence model. Always compare both
    # sides of the same lesson, never use a global nearest-neighbour alone.
    samples=vectors[start:end]
    center=[sum(col)/len(col) for col in zip(*samples)]
    def centered(v):
        return _unit([a-b for a,b in zip(v,center)])
    target=centered(vectors[0])
    scores=[sum(a*b for a,b in zip(target,centered(v))) for v in samples]
    positive=sorted(scores[:negative-start],reverse=True)
    hard=max(scores[negative-start:])
    return positive[1],(positive[0]+positive[1])/2-hard,hard


def _card_examples(c,query,*,test_fixtures):
    if project(c,query) is not None:
        return []
    if c.execute("SELECT 1 FROM dirty LIMIT 1").fetchone():
        return []
    if c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0",(fold(query),)).fetchone():
        return []
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='link_review'").fetchone():
        if c.execute("SELECT 1 FROM link_review LIMIT 1").fetchone():
            return []
    rows=c.execute("""SELECT p.id,p.rev,p.kind,p.note,p.tags,a.id AS eid,a.rev AS erev,a.positive,a.negative
      FROM cards a JOIN cards p ON a.parent=p.id AND p.rev=a.parent_rev
      WHERE p.status='active' AND a.status='active' AND a.kind='paraphrase'
      AND ( (p.kind='owner' AND p.who='self') OR (? AND p.kind='fixture') )
      AND p.parent IS NULL AND p.topic='custom' AND p.on_day='' AND p.lane='daily'
      AND coalesce(p.lenses,'')='' AND coalesce(p.origin,'')=''
      AND NOT EXISTS(SELECT 1 FROM contexts WHERE card=p.id)
      AND NOT EXISTS(SELECT 1 FROM links WHERE src=p.id OR dest=p.id)
      AND NOT EXISTS(SELECT 1 FROM separate WHERE a=p.id OR b=p.id)
      ORDER BY p.id,a.id LIMIT 33""",(test_fixtures,)).fetchall()
    if len(rows)>32:return []
    allowed=[]
    for row in rows:
        test=dict(state="hit",facts=[dict(id=row["id"],rev=row["rev"],note=row["note"])])
        words=[row["note"],*row["positive"].split("|"),*row["negative"].split("|")]
        if (matching(c," ".join(words)) or filter_old(c,query,test)!=test or
                any(len(s.encode())>512 for s in words)):
            continue
        if c.execute("""SELECT 1 FROM cards WHERE id<>? AND lane='daily' AND
                  parent IS NULL AND status='active' AND tags=?""",(row["id"],row["tags"])).fetchone():
            continue
        allowed.append(dict(row))
    return allowed


def rank(encode,query,cards):
    texts=[query]
    refs=[]
    for r in cards:
        pos=r["positive"].split("|")
        neg=r["negative"].split("|")
        if len(pos)<2 or not all(pos+neg):
            return None
        start=len(texts)
        texts.extend([r["note"],*pos])
        middle=len(texts)
        texts.extend(neg)
        refs.append((r,start,middle,len(texts)))
    if not refs or len(texts)>256:
        return None
    vectors=[_unit(v) for v in encode(texts)]
    require(len(texts)==len(vectors) and len({len(v) for v in vectors})==1)
    winners,deny={},set()
    # One form of centering can put an unrelated parent ahead of the actual
    # topic. Require the strongest independent uncentered candidate as well.
    raw={}
    for r,i,j,n in refs:
        dots=[sum(a*b for a,b in zip(vectors[0],v)) for v in vectors[i:n]]
        first,second=sorted(dots[:j-i],reverse=True)[:2]
        raw[r["eid"]]=(first,second,(first+second)/2,max(dots[j-i:]))
    for r,i,j,n in refs:
        first,second,mean,hard=raw[r["eid"]]
        competitor=max((raw[other["eid"]][2] for other,*_ in refs if other["id"]!=r["id"]),default=-1)
        if getattr(encode,"metric",None)=="bge-zh-v1.5-cls":
            # Scores are encoder-specific. Evidence is advisory even on success.
            if hard>=.76 or mean-hard<-.04:
                deny.add(r["id"])
            ok=(first>=.58 and second>=.50 and mean-hard>=.04 and mean-competitor>=.075)
        else:
            support,gain,veto=_vote(vectors,i,j,n)
            if veto>=.28 or gain<-.06:
                deny.add(r["id"])
            ok=support>=.12 and gain>=.11 and mean>competitor and mean>hard
        if not _anchor(query,r):
            continue
        if hard>first+.025:
            deny.add(r["id"])
        if ok:
            winners[r["id"]]=r
    winners={k:v for k,v in winners.items() if k not in deny}
    return next(iter(winners.values())) if len(winners)==1 else None


def bind(vault,encode,*,test_fixtures=False):
    require(vault.scope=="private" and callable(encode))
    require(type(test_fixtures) is bool and (not test_fixtures or vault.owner=="offline-pilot"))
    def query(args,active):
        q=args["query"]
        if (suppressed(q) or len(q)>120 or VETO.search(fold(q))
                or not SIGNAL.search(fold(q)) or not active()):
            return dict(status="skip")
        rev=vault.checkpoint()
        with vault.tx() as c:
            cards=_card_examples(c,q,test_fixtures=test_fixtures)
        if not cards or not active():
            return dict(status="miss")
        winner=rank(encode,q,cards)
        # _anchor already checked place names against the approved positive
        # examples as well. Factual attributes still need support in the note.
        if not winner or missing_attribute(q,winner["note"]):
            return dict(status="miss")
        if not active() or vault.checkpoint()!=rev:
            return dict(status="stale")
        with vault.tx() as c:
            if winner not in _card_examples(c,q,test_fixtures=test_fixtures):
                return dict(status="stale")
        record={k:winner[k] for k in ("id","rev","note")}
        record.update(via="contrast",example_set=winner["eid"],example_rev=winner["erev"])
        result=dict(status="reference_only",decision="reference_only",references=[record],
                    hint="只作线索，不据此判断意愿、关系或授权。")
        if len(json.dumps(result,ensure_ascii=False).encode())>1200:
            return dict(status="budget")
        return result if active() and vault.checkpoint()==rev else dict(status="stale")
    return query


def mac_helper(executable):
    """Only trusted host code can supply a compiled helper, never a request field."""
    exe=Path(executable)
    require(exe.is_absolute() and exe==exe.resolve() and exe.is_file() and os.access(exe,os.X_OK))
    initial=exe.stat()
    require(initial.st_uid==os.getuid() and not initial.st_mode & 0o022)
    def encode(texts):
        stat=exe.stat()
        require((initial.st_ino,initial.st_dev,initial.st_mtime_ns,initial.st_mode)==
                (stat.st_ino,stat.st_dev,stat.st_mtime_ns,stat.st_mode))
        raw=json.dumps(texts,ensure_ascii=False).encode()
        require(0<len(raw)<=131072)
        p=subprocess.run([str(exe)],input=raw+b"\n",stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                         timeout=8,check=True)
        require(len(p.stdout)<6000000)
        return json.loads(p.stdout)
    return encode
