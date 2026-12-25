"""Conservative exact lookup for existing RC15 daily records, without importing RC37.

Only current, owner-authored records with explicit matching tags participate.
Context, time-bound, review, combined, dependent and ambiguous cases stay with
their respective clients. A failed gate does not retry another corpus.
"""
import re

_EXPLICIT = re.compile(r"(?:请|帮我|替我)?(?:上回|上次|之前|还记得|记得|查一下|帮我看看|我想知道)?"
                       r"(?P<tag>[a-z0-9一-鿿]{2,45}?)(?:在什么地方|在哪里|在哪儿|在哪|怎么放|放在哪儿|"
                       r"放在哪|放哪里|收在哪|收在哪里|是什么|是多少|是几号|是几|怎么写|什么来着|"
                       r"来着|几号|是谁|呢|吗|呀|啊)?$")
_FORBID = re.compile(r"今天|明天|昨天|去年|以前的|去年|周末|几月|生日|日期|星期|周几|哪天|"
                     r"听说|他人|别人|同事|说的不是|如果|还没|笑话|不对|又改|联系|如何|查资料|猜猜|"
                     r"(?:朋友|妈妈|爸爸|他|她|同学|同事|姐姐|妹妹|哥哥|弟弟)的")


def lookup(c, query, *, private):
    from .ledger import fold, filter_old, hold, suppressed, SECRET, matching
    from .basis import incompatible
    miss = dict(state="miss", facts=[])
    if not private or type(query) is not str or len(query)>120 or suppressed(query):
        return miss
    q=fold(query)
    if not _EXPLICIT.fullmatch(q) or _FORBID.search(q) or re.search(r"[:：\n]",query):
        return miss
    if c.execute("SELECT 1 FROM aliases WHERE phrase=? AND permit=0",(q,)).fetchone():
        return dict(state="skip",facts=[])
    if c.execute("SELECT 1 FROM dirty LIMIT 1").fetchone():
        return hold()
    stem=re.sub(r"^(?:请|帮我|替我)?(?:上回|上次|之前|还记得|记得|查一下|帮我看看|我想知道)?","",q)
    forms={q,stem}
    for text in tuple(forms):
        forms.add(re.sub(r"(?:在什么地方|在哪里|在哪儿|在哪|怎么放|放在哪儿|放在哪|放哪里|收在哪|"
                         r"收在哪里|是什么|是多少|是几号|是几|怎么写|什么来着|来着|是谁|呢|吗|呀|啊)$","",text))
        forms.add(re.sub(r"是?几号(?:来着)?$","编号",text))
    keys=sorted({"t"+form[:8] for form in forms if len(form)>=2})
    marks=",".join("?" for _ in keys)
    rows=c.execute(f"""SELECT DISTINCT a.* FROM cues i JOIN cards a ON a.id=i.card
        WHERE i.cue IN ({marks}) AND a.status='active' AND a.lane='daily' AND a.parent IS NULL
        LIMIT 65""",keys).fetchall()
    if len(rows)>64:
        return hold()
    hits=[]
    for row in rows:
        tags=re.split("[,，、;；]",row["tags"])
        if any("+" not in tag and fold(tag) in forms for tag in tags):
            hits.append(row)
    if not hits:
        return miss
    if len(hits)!=1:
        return hold()
    row=hits[0]
    k=row["id"]
    if (row["on_day"] or row["topic"]!="custom" or row["lenses"] or row["origin"] or SECRET.search(row["note"])
            or incompatible(query,row["note"]) or matching(c,row["note"])
            or c.execute("SELECT 1 FROM contexts WHERE card=?",(k,)).fetchone()
            or c.execute("SELECT 1 FROM links WHERE src=? OR dest=?",(k,k)).fetchone()
            or c.execute("SELECT 1 FROM separate WHERE a=? OR b=?",(k,k)).fetchone()):
        return hold()
    ref=dict(note=row["note"], kind="owner", who="self", id=k, rev=row["rev"], via="owner_tag")
    checked=filter_old(c,query,dict(state="hit",facts=[ref],route="daily"))
    if checked.get("decision")=="abstain":
        return checked
    if row["kind"]=="proposal":
        # RC37 permits an approved proposal only as a tool-supplied reference.
        # Leave it to the explicit, same-library read path, never auto-inject it.
        return miss
    if row["kind"]!="owner" or row["who"]!="self":
        return hold()
    return checked
