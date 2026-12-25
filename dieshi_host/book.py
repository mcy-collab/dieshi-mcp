"""A user-run local owner surface. No data migration, remote endpoint or agent rights."""
from datetime import datetime
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import webbrowser
from dieshi_core.engine import Engine
from dieshi_core.ledger import Vault, Invalid, Owner, require, fold, opaque
from .review import Review
from .reader import PERSONAL, config
from .desk import LocalServer

ASSETS={"/":("book.html","text/html; charset=utf-8"),"/book.js":("book.js","text/javascript; charset=utf-8"),
        "/desk.css":("desk.css","text/css; charset=utf-8"),"/book.css":("book.css","text/css; charset=utf-8"),
        "/paper.svg":("paper.svg","image/svg+xml")}


def proposed(path):
    # This is an unsigned hint. No authority, notes, code or URLs are accepted.
    require(path.is_absolute() and path.resolve()==path and path.is_file() and path.stat().st_size<=2048)
    d=json.loads(path.read_bytes())
    require(type(d) is dict and set(d)=={"subject","relation","exclude","references"})
    require(type(d["subject"]) is str and re.fullmatch(r"[一-鿿a-zA-Z0-9]{2,10}",d["subject"]))
    require(d["relation"] in ("伴侣","搭档","朋友","同事","队友") and d["exclude"] in ("儿子","弟弟","哥哥"))
    require(type(d["references"]) is list and 1<=len(d["references"])<=6)
    require(all(type(s) is str and re.fullmatch(r"(?:Work|ChatGPT):[a-f0-9-]{36}:[a-f0-9-]{36}",s)
                for s in d["references"]))
    return d


def split(s):
    require(type(s) is str and len(s)<=320)
    return list(dict.fromkeys(t.strip() for t in re.split("[,，、]",s) if t.strip()))


class Book:
    def __init__(self,path,proposal=None):
        self.home=Path(path)
        require(self.home.is_absolute() and self.home.resolve()==self.home and self.home.parent.is_dir())
        self.hint=proposal
        self.lock=threading.RLock()
        self.v=self.window=self.e=self.permit=None
        self.proof=secrets.token_hex(18)
        if self.home.exists():
            self.attach(Vault(self.home,**PERSONAL))

    def attach(self,v):
        self.v=v
        # The owner form works without any plugin installed.
        try:
            from dieshi_plugins.address import ADDRESS,suggest
            self.address,self.suggest=ADDRESS,suggest
        except ImportError:
            self.address=self.suggest=None
        self.e=Engine(v,approved=(self.address,) if self.address else ())
        self.replace()

    def close(self):
        if self.window:
            self.window.close()
            self.ui.pending=None

    def replace(self):
        self.close()
        self.proof=secrets.token_hex(18)
        self.session=secrets.token_hex(18)
        self.window=self.e.bind(session=self.session,**PERSONAL)
        self.ui=Review(self.v,session=self.session)
        self.permit=None

    def helper(self,on):
        require(self.address and type(on) is bool,"此精简版没有称呼插件，请直接填写。")
        r=self.e.plugins
        m=self.address
        if not on:
            if r.status(self.session):
                r.remove(m.id)
            self.permit=None
            self.ui.pending=None
            return
        if not r.status(self.session):
            r.install(m,self.suggest)
        self.permit=r.enable(m.id,session=self.session,version=m.version,permissions=m.permissions)

    def state(self):
        result=dict(ready=self.v is not None,window=self.proof,home=str(self.home))
        if not self.v:
            return result
        data=self.v.history()
        rows=[]
        for d in data:
            if d["state"] not in ("active","held","replaced","retired") or not d["decided"]:
                continue
            rows.append(dict(id=d["seq"],state=d["state"],subject=d["subject"],note=d["note"],
                        facet=d["facet"],when=datetime.fromtimestamp(d["decided"]).strftime("%Y-%m-%d %H:%M"),
                        triggers=json.loads(d["triggers"]),refs=d.get("locators",[])))
        suggested=False
        if self.hint is not None and self.hint.is_file():
            try:
                hint=proposed(self.hint)
                suggested=all(fold(r["subject"])!=fold(hint["subject"]) for r in rows)
            except (OSError,ValueError,TypeError):
                pass   # A missing or malformed optional draft must not lock the book.
        return dict(**result,rows=rows,available=self.address is not None,
                    helper=self.e.plugins.valid(self.permit,self.session),suggested=suggested)

    def preview(self,data):
        kind=data["kind"]
        refs=[]
        self.ui.pending=None
        if kind=="direct":
            subject=data["subject"].strip()
            require(len(fold(subject))>=2,"请把这件事写成至少两个字的主题。")
            terms=split(data.get("triggers",""))
            draft=dict(subject=subject,facet="note",status="draft",
                       triggers=list(dict.fromkeys([subject,*terms])),
                       note=data["note"].strip(),exclusions=split(data.get("exclude","")))
        else:
            require(self.e.plugins.valid(self.permit,self.session),"请开启本窗口的称呼插件，或直接填写。")
            if kind=="hint":
                require(self.hint is not None)
                hint=proposed(self.hint)
                refs=hint["references"]
                sentence=hint["subject"]+"是我的"+hint["relation"]+"，别再叫他"+hint["exclude"]+"。"
            else:
                require(kind=="sentence")
                sentence=data["sentence"]
            draft=self.window.invoke(self.permit,self.address.action,dict(text=sentence))
            require(draft.get("status")=="draft","这句可能是引语或对象不明确，请直接填写。未保存。")
            if kind=="hint":
                require(draft["subject"]==hint["subject"])
                require(not self.v.history(hint["subject"]),"已经有这个人的记录，请在原记录基础上手动核对。")
        return self.ui.present(secrets.token_hex(18),draft,locators=refs)

    def act(self,data):
        with self.lock:
            require(type(data) is dict)
            op=data.get("op")
            if op=="state":
                return self.state()
            require(data.get("window")==self.proof,"已经换窗，请刷新后按当前资料继续。")
            if op=="create":
                require(self.v is None and data.get("confirmed") is True and not self.home.exists(),
                        "目录已存在或没有确认，新库未创建。请重新打开并核对。")
                self.attach(Vault.create(self.home,**PERSONAL))
                return self.state()
            require(self.v is not None,"请先确认新建个人库。")
            extra={}
            if op=="new":
                self.replace()
            elif op=="helper":
                self.helper(data["enabled"])
            elif op=="preview":
                extra["confirm"]=self.preview(data)
            elif op=="decide":
                extra["accepted"]=self.ui.decide(data["proposal"],confirmed=data["yes"])
            elif op in ("pause","resume","withdraw"):
                require(data.get("confirmed") is True)
                seq=data["id"]
                if op=="resume":
                    Owner(self.v).resume(seq)
                else:
                    Owner(self.v).suspend(seq,withdraw=op=="withdraw")
                self.ui.pending=None
            elif op=="probe":
                q=data["query"]
                answer=data.get("answer","")
                require(type(q) is str and 0<len(q.strip())<=240 and type(answer) is str and len(answer)<=1000)
                t,slot=self.window.prepare(q)
                rows=json.loads(slot["block"].split("\n",1)[1])["facts"] if slot["block"] else []
                check=(self.window.finish(t,q,answer.strip() or "核对完毕。")["status"] if t else "skip")
                if check=="stale":
                    require(False,"资料刚更新，请重试。")
                extra["result"]=dict(notes=[row["note"] for row in rows],status=check,
                                     checked=bool(answer.strip()),decision=slot.get("decision"),
                                     units=len(slot["block"].encode()))
            elif op=="config":
                extra["config"]=config(self.home)
            elif op=="backup":
                target=self.home.with_name(self.home.name+"-备份-"+datetime.now().strftime("%Y%m%d-%H%M%S")
                                           +"-"+secrets.token_hex(3))
                saved=self.v.snapshot(target)
                extra["backup"]=str(saved.home)
            else:
                raise Invalid("没有这个操作。")
            return dict(self.state(),**extra)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home",type=Path,required=True)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--draft",type=Path)
    parser.add_argument("--restore-from",type=Path)
    args=parser.parse_args()
    os.umask(0o077)
    try:
        if args.restore_from:
            Vault(args.restore_from,**PERSONAL).snapshot(args.home)
            print("备份已核对并恢复到新目录。原库和原备份均保留。")
            return 0
        desk=Book(args.home,args.draft)
        with LocalServer(desk,ASSETS) as srv:
            print("叠时 · 本人书页　仅本机。连接含临时凭据，请勿转发或截图。",flush=True)
            print(srv.url,flush=True)
            if not args.no_browser:
                webbrowser.open(srv.url)
            try:
                srv.serve_forever(poll_interval=.15)
            except KeyboardInterrupt:
                pass
            finally:
                desk.close()
    except Exception:
        print("没有打开指定目录。请核对个人库目录、权限和可用端口。恢复时须指定未占用的新目录。未覆盖原库。",
              file=sys.stderr)
        return 2
    return 0
