"""A local demonstration with a fixed synthetic room. No model or remote tool."""
from datetime import datetime, timezone
from pathlib import Path
import json
import secrets
import time
import threading
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault, Invalid, require
from dieshi_host.review import Review
from dieshi_host.official import Official
from dieshi_plugins.address import ADDRESS, suggest, nickname
from dieshi_plugins.official import HEARTWAVE
from dieshi_plugins.heartwave import READ,WRITE,TARGET,KINDS

DEMO=dict(owner="fictional-reader",scope="private")


class DemoHeart:
    """The demo cannot switch to any real transport."""
    def __init__(self):
        self.version=0
        self.events=set()
        self.stamp=None
        self.calls=[]

    def __call__(self,name,args):
        if name==READ and not args:
            self.calls.append("读取" if not self.calls or self.calls[-1]!="写入" else "回读")
            return dict(agent=TARGET,revision=self.version,lastConversationAt=self.stamp,
                        consciousness="awake" if self.events else "sleeping")
        require(name==WRITE and set(args)=={"event_id","text"} and args["text"]==KINDS["official.exchange"])
        self.calls.append("写入")
        before=self.version
        k=args["event_id"]
        new=k not in self.events
        if new:
            self.events.add(k)
            self.version+=1
            self.stamp=datetime.now(timezone.utc).isoformat()
        return dict(ok=True,event_id=k,written=new,duplicate=not new,interaction=dict(applied=new),
                    revision=dict(before=before,after=self.version))


class Desk:
    """Local trusted UI for synthetic cases only. Always keep demo state separate."""
    def __init__(self, path):
        path=Path(path)
        self.lock=threading.RLock()
        self.peer=DemoHeart()
        self.wave=None
        self.permit=None
        self.turn=0
        self.window_no=0
        fresh=not path.exists()
        self.vault=(Vault.create if fresh else Vault)(path,**DEMO)
        self.engine=Engine(self.vault,approved=(ADDRESS,HEARTWAVE))
        self.engine.plugins.install(ADDRESS,suggest)
        self.new_window()
        if fresh:
            card=self.review.present("example",nickname("船长"))
            self.review.decide(card["proposal"],confirmed=True)
        require(self.vault.history("本人称呼"),"示例库不完整，请检查原目录，系统没有重建。")

    def new_window(self):
        if self.window_no:
            self.set_wave(False)
            self.window.close()
        self.permit=None
        self.window_no+=1
        self.session=secrets.token_hex(16)
        self.window=self.engine.bind(session=self.session,**DEMO)
        self.review=Review(self.vault,session=self.session)
        self.last=None
        self.wave=None

    def set_wave(self,on):
        if not on:
            if self.wave:
                self.wave.disable()
            self.wave=None
            return
        if self.wave:
            return
        self.wave=Official(self.engine,owner=DEMO["owner"],session=self.session,
          installation="demonstration",queue=self.vault.home/("demo-"+self.session+".sqlite"),
          call_tool=self.peer,granted=lambda:self.wave is not None)
        self.wave.enable()

    def heart(self,kind,turn):
        if not self.wave:
            return "disabled"
        record=dict(session_id=self.session,turn_id=turn,hook_event_name=kind,stop_hook_active=False)
        return self.wave.event(record,owner=DEMO["owner"],live=True,human=True)["status"]

    def current(self):
        rows=self.vault.history()
        return [dict(id=r["seq"],state=r["state"],subject=r["subject"],note=r["note"],
                     when=datetime.fromtimestamp(r["decided"]).strftime("%m/%d %H:%M"))
                for r in rows if r["decided"] and r["state"] in ("active","replaced","held","retired")]

    def state(self):
        with self.lock:
            r=self.engine.plugins
            rows=self.current()
            name=next(row["note"] for row in rows if row["subject"]=="本人称呼" and row["state"]=="active")
            installed=any(x["id"]==ADDRESS.id for x in r.status(self.session))
            return dict(window=self.window_no,active=name,history=rows[:30],installed=installed,
                        helper=r.valid(self.permit,self.session),wave=self.wave is not None,
                        count=self.peer.version,steps=self.peer.calls[-3:],turn=self.turn,latest=self.last)

    def toggle(self,on):
        r=self.engine.plugins
        if on:
            if not self.state()["installed"]:
                r.install(ADDRESS,suggest)
            self.permit=r.enable(ADDRESS.id,session=self.session,version=ADDRESS.version,
                                permissions=ADDRESS.permissions)
        else:
            if self.state()["installed"]:
                r.remove(ADDRESS.id)
            self.permit=None
            self.review.pending=None

    def act(self,data):
        with self.lock:
            require(type(data) is dict)
            op=data.get("op")
            out={}
            if op!="state":
                require(data.get("window")==self.window_no,"刚刚换过窗口，请刷新查看当前记录。")
            if op=="window":
                self.new_window()
            elif op=="helper":
                require(type(data["on"]) is bool)
                self.toggle(data["on"])
            elif op=="wave":
                require(type(data["on"]) is bool)
                self.set_wave(data["on"])
            elif op in ("draft","direct"):
                text=data["text"]
                require(type(text) is str and 0<len(text)<=160)
                if op=="direct":
                    draft=nickname(text.strip())
                else:
                    require(self.state()["helper"],"请先在插件里打开称呼纠正，或选择直接填写。")
                    draft=self.window.invoke(self.permit,ADDRESS.action,dict(text=text))
                require(draft.get("status")=="draft","这句话可能是转述，或对象还不清楚。请直接填写现在想用的称呼。")
                out["confirm"]=self.review.present(secrets.token_hex(12),draft)
            elif op=="decide":
                out["accepted"]=bool(self.review.decide(data["proposal"],confirmed=data["yes"]))
            elif op=="say":
                text=data["text"]
                require(type(text) is str and 0<len(text.strip())<=180)
                turn=secrets.token_hex(12)
                self.turn+=1
                self.heart("UserPromptSubmit",turn)
                try:
                    ticket,slot=self.window.prepare(text)
                    facts=json.loads(slot["block"].split("\n",1)[1])["facts"] if slot["block"] else []
                    note=" ".join(x["note"] for x in facts)
                    if len(facts)==1 and facts[0]["facet"]=="address.self":
                        name=note.removeprefix("本人目前希望被称作").removesuffix("。")
                        reply=name+"，欢迎回来。"
                    elif len(facts)==1 and facts[0]["facet"]=="address":
                        text_now=note.split("。",1)[0].removeprefix("据用户本人确认，")
                        reply=(text_now.replace("是用户的","是你的")+"。"
                               if "是用户的" in text_now else "我会直接叫"+facts[0]["subject"]+"。")
                    elif facts:
                        reply=note
                    else:
                        reply="这一轮不带入个人资料。"
                    answer=data.get("answer","")
                    require(type(answer) is str and len(answer)<=180)
                    check=self.window.finish(ticket,text,answer.strip() or reply) if ticket else dict(status="skip")
                    self.last=dict(action=slot["action"],note=note,
                        reply=check.get("text") if check["status"]=="ready" else None,
                        status=check["status"],bytes=len(slot["block"].encode()),
                        wave=self.heart("Stop",turn))
                except BaseException:
                    self.heart("Interrupt",turn)
                    raise
            elif op!="state":
                raise Invalid("没有这个操作。")
            return dict(self.state(),**out)
