"""Owner-dated events. Explicit lookup only, no guesses about missing days."""
import re
from . import followup
from .logic import target,check,validate
CLOCK=r'(?:[01]\d|2[0-3]):[0-5]\d'
STAMP=re.compile('^('+CLOCK+r')\s+\S')
ASK=re.compile(r'(?P<day>前天|昨天|今天|明天|后天|[0-9]{4}-[0-9]{2}-[0-9]{2})\s+(?P<tag>[^\s]+)(?:\s+(?P<which>最早|最晚|'+CLOCK+'))?')
def event_note(note):
    check(STAMP.match(validate(note)),'事件须以北京时间 HH:MM 和空格开头')
def lookup(db,q,ref):
    miss=dict(state='weak',decision='abstain',facts=[],hint='请限定日期、检索词，必要时补充最早、最晚或 HH:MM。')
    m=ASK.fullmatch(q.strip())
    if not m:return miss
    dt=target(m['day'],ref)
    if not dt:return miss
    with db.tx() as con:
        rows=[dict(r) for r in con.execute("SELECT id,rev,note,tags,origin,who,on_day FROM cards WHERE lane='event' AND status='active' AND on_day=? ORDER BY substr(note,1,5),id",(dt,))
              if any(m['tag']==tag.strip() for tag in re.split('[，,、；;]',r['tags']))]
        if followup.held(con, (r["id"] for r in rows)):return followup.hold()
    if not rows:return dict(state='miss',facts=[],event_day=dt)
    w=m['which']
    if w:
        minute={'最早':rows[0]['note'][:5],'最晚':rows[-1]['note'][:5]}.get(w,w)
        rows=[r for r in rows if r['note'][:5]==minute]
        if len(rows)!=1:return miss
    if len(rows)>5:return miss
    for r in rows:
        del r['tags']
        r.update(lane='event',kind='owner')
        if db.scope=='work':
            for key in ('origin','who','id','rev'):del r[key]
    return dict(state='partial',decision='reference_only',event_day=dt,facts=[],references=rows,
                hint='按北京时间排列。仅覆盖已确认记录，不推断实际次数。')
