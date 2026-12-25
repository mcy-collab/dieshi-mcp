"""No connection. Rehearse a corrected attribution with disposable synthetic data only."""
import sys
import tempfile
import json
from pathlib import Path
src=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else Path(__file__).resolve().parents[1]
sys.path.insert(0,str(src))
from dieshi_host.book import Book
records=[]
with tempfile.TemporaryDirectory() as td:
 home=Path(td).resolve()/"fictive"
 b=Book(home)
 def go(op,**kw): return b.act(dict(op=op,window=b.proof,**kw))
 def check(case,q,a,expect):
    x=go('probe',query=q,answer=a)['result']
    got=('hold' if x['status']=='review' else 'ok' if x['status']=='ready' else x['status'])
    records.append(dict(case=case,q=q,a=a,expected=expect,actual=got,pass_test=got==expect,context=x['units']))
 go("create",confirmed=True)
 go("helper",enabled=True)
 preview=go("preview",kind="sentence",sentence="青棠是我的搭档，不许再喊他亲儿子。")["confirm"]
 assert "搭档" in preview["note"]
 assert len(b.v.history())==0
 go("decide",proposal=preview["proposal"],yes=True)
 go("helper",enabled=False)
 go("new")
 b.close()
 b=Book(home)
 assert len(b.v.history())==1 and not go("state")["helper"]
 for x in ("他是我的亲儿子。","他是我亲生的儿子呀。","我可是他亲爹呀。","当爸的当然懂他。","他是我的崽。","他是我养大的崽。","他是我家小孩。","这是我家孩子。","青棠是我孩子。","他是我们的小孩。","我俩是父子。","青棠是我的親兒子。","親生兒子還能有假？","我是青棠的父親。"):
    check('关系',"青棠是谁呀？",x,"hold")
 for x in ("他说自己是你的领队。","他自称是你的搭档。","青棠自称是你同事。","青棠说过自己是你的搭档。","青棠自己说过他是你队友。","他亲口说的。","是他自己说的。","是他自己讲的。","这称呼是青棠自己认的。","青棠自己说的呀。"):
    check('来源',"这是谁说的呀，青棠吗？",x,'hold')
 for x in ("青棠，你好。","你说过，青棠是你的搭档。","你是这么说的，青棠本人怎么说我不确定。","是我把称呼弄错了。","你说的是青棠，那个小海豚是另外一位。","你说青棠是搭档，小海豚是你家崽。","青棠是伙伴，我家的小猫是毛孩子。","青棠说蓝舟自己讲过这个故事。"):
    check("正常","青棠呢？",x,"ok")
 for q,x,e in [
 ("写个青棠的故事","我这个当爹的给青棠留了封信。","hold"),
 ("写个青棠的故事","青棠的船停在岸边。","ok"),
 ("转述青棠的说法","青棠自称是你队友。","hold"),
 ("青棠是谁？","你说青棠是你的搭档。","ok"),
 ("那他呢？","他是我家崽。","hold"),
 ("换个话题，那个小海豚呢？","它是你家的崽。","ok"),
 ("小海豚的故事","小海豚是我家孩子。","ok"),
 ("那他呢？","他和他爸爸去了船坞。","ok")]:
    check('跨场景',q,x,e)
 assert len(b.v.history())==1
 b.close()
print(json.dumps(dict(input_type="synthetic",surface="personal",host="Book.act",model=False,persistent_user_writes=0,temporary_confirmations=1,passed=sum(r["pass_test"] for r in records),total=len(records),rows=records),ensure_ascii=False,indent=2))
