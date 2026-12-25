"""A trusted UI turns a one-turn suggestion into an explicit owner decision.

Never register this class as a model tool. All evidence is scoped to the current
owner and window. The pending proposal stays in memory until the user signs off.
"""
from dataclasses import dataclass
import json
import secrets
import time
from dieshi_core.ledger import Owner, require, hashed, fold, flat, tokens, opaque


@dataclass(frozen=True)
class Proposal:
    id: str
    revision: int
    expires: float
    fields: str
    event: str
    locators: tuple


class Review:
    def __init__(self, vault, *, session, clock=time.monotonic):
        self.vault, self.clock = vault, clock
        self.session = session
        self.pending = None

    def present(self, event, draft, *, locators=()):
        self.pending = None
        require(self.vault.scope=="private" and type(draft) is dict and draft.get("status")=="draft")
        require(set(draft)=={"status","subject","facet","triggers","note","exclusions"})
        require(draft["facet"] in ("address","address.self","note"))
        require(type(locators) in (tuple,list) and len(locators)<=8)
        locators=tuple(opaque(x) for x in locators)
        flat(draft["note"],360)
        require(len(fold(flat(draft["subject"],48)))>=2 and tokens(draft["triggers"]))
        terms=tokens(draft["exclusions"],1,reviewed=draft["facet"]=="address")
        require(not any(term in fold(draft["note"]) for term in terms),
                "当前说法里还有希望停用的内容，请分开填写。")
        rev=self.vault.checkpoint()
        history=self.vault.history(draft["subject"])
        row=next((x for x in history if x["facet"]==draft["facet"] and
                  x["state"] in ("active","held","retired")),None)
        base=row["seq"] if row else 0
        fields={k:v for k,v in draft.items() if k!="status"}
        if row and row["facet"]=="address.self":
            prev=row["note"].removeprefix("本人目前希望被称作").removesuffix("。")
            if draft["exclusions"]:
                require(draft["exclusions"]==[prev],"原称呼和当前记录不同，请直接说「以后叫我……」。")
            name=draft["note"].removeprefix("本人目前希望被称作").removesuffix("。")
            require(draft["note"]=="本人目前希望被称作"+name+"。")
            require(fold(prev)!=fold(name),"已经是这个称呼了，不需要重复保存。")
            if prev not in draft["note"]:
                fields["exclusions"]=[prev]
            if any(fold(name) in json.loads(h["exclusions"]) for h in history
                   if h["facet"]==row["facet"] and h["state"] in ("active","held","retired","replaced")):
                fields["reinstate"]=name
        fields["base"]=base
        require(rev==self.vault.checkpoint())
        prop=Proposal(secrets.token_hex(18),rev,self.clock()+300,
                      json.dumps(fields,ensure_ascii=False),hashed(self.session+"|"+event),locators)
        self.pending=prop
        return dict(proposal=prop.id,note=fields["note"],subject=fields["subject"],
                    previous=row["note"] if row and row["state"]=="active" else None,
                    exclusions=fields["exclusions"],reinstate=fields.get("reinstate"),
                    triggers=fields["triggers"],locators=locators)

    def decide(self, proposal, *, confirmed):
        prop=self.pending
        require(prop is not None and type(confirmed) is bool and type(proposal) is str
                and secrets.compare_digest(prop.id,proposal),"这条提议已经处理。请刷新后再试。")
        self.pending=None
        if not confirmed:
            return None
        require(prop.expires>=self.clock() and self.vault.checkpoint()==prop.revision,
                "这条提议已经过期或有了新记录，请重新核对。")
        return Owner(self.vault).confirm(expected=prop.revision,locators=prop.locators,
               fields=dict(event=prop.event,source=prop.event,**json.loads(prop.fields)))
