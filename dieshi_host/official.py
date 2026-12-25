"""In-process hook receiver for a verified local Work/Codex host.

Only call from a host event handler, not a model tool. The host verifies identity
and supplies the trusted installation id and a preauthenticated MCP transport.
"""
import time
import re
import unicodedata
from dieshi_core.ledger import opaque, require, hashed
from dieshi_plugins.official import HEARTWAVE, Interaction
from dieshi_plugins.heartwave import event_key, Outbox, SOURCE


def identifiers(envelope):
    """Local only. Text may veto a receipt but cannot authorize one."""
    if (type(envelope) is not dict or envelope.get("agent_id") or envelope.get("subagent_id")
            or envelope.get("agent_type") or envelope.get("is_replay", False) is not False
            or any(envelope.get(flag) for flag in ("is_automation","background","temporary","incognito","archived"))):
        return None
    fields=("hook_event_name","session_id","turn_id")
    if not all(type(envelope.get(k)) is str and SOURCE.fullmatch(envelope[k]) for k in fields):
        return None
    minimal={k:envelope[k] for k in fields}
    kind=minimal["hook_event_name"]
    if kind=="Stop":
        if envelope.get("stop_hook_active") is not False:
            return None
        minimal["stop_hook_active"]=False
    elif kind=="UserPromptSubmit":
        if "prompt" in envelope:
            text=envelope["prompt"]
            if type(text) is not str or not text.strip():
                return None
            scrub=re.sub(r"[\s，,、。；;：:\u200b]","",unicodedata.normalize("NFKC",text))[:250000]
            if (len(text)>250000 or re.search(
                    r"(?:别|不必|不要|不许|不用|禁止|请勿|关闭|关掉|不想|无需|不准|停止|暂停|停用|不).{0,14}"
                    r"(?:心潮|写入|记录|记下|存档|留痕|保存|记住|记忆|写进|上报|打卡|落库|同步|上传|更新|报到|留记录|记这)"
                    r"|(?:心潮|本轮|这段|这次).{0,8}(?:别记|别写|不记|不存|不写|免记|跳过|关闭|停用|不更新)"
                    r"|(?:隐身模式|临时聊天|无痕模式|do(?:n't|not)(?:save|record|log|remember))",scrub,re.I)):
                return None
    elif kind!="Interrupt":
        return None
    return minimal


class Official:
    def __init__(self, engine, *, owner, session, installation, queue, call_tool,
                 granted, clock=time.time):
        require(engine.vault.scope == "private" and engine.vault.owner == owner)
        self._owner, self._session = opaque(owner), opaque(session)
        self._engine, self._clock = engine, clock
        self._window = engine.bind(owner=owner, scope="private", session=session)
        self._granted = granted
        self._permit = None
        self._spec = (queue, hashed(opaque(installation)+"|"+session), call_tool)
        self._queue = None

    def enable(self):
        require(self._granted() is True, "需要本人的心潮写入和回读许可。")
        r = self._engine.plugins
        if r.valid(self._permit, self._session):
            return
        path, instance, call_tool = self._spec
        self._queue = Outbox(path, owner=self._owner, instance=instance, clock=self._clock)
        self._plugin = Interaction(self._queue, self._session, call_tool, granted=self._granted)
        r.attach(HEARTWAVE, self._plugin, session=self._session)
        self._permit = r.enable(HEARTWAVE.id, session=self._session,
                                permissions=HEARTWAVE.permissions, version=HEARTWAVE.version)

    def disable(self):
        r = self._engine.plugins
        if r.valid(self._permit, self._session):
            r.disable(HEARTWAVE.id, session=self._session)
        self._permit = None

    def _invoke(self, phase, key, at):
        if not self._engine.plugins.valid(self._permit, self._session):
            return {"status":"disabled"}
        if self._granted() is not True:
            self.disable()
            return {"status":"denied"}
        return self._window.invoke(self._permit, HEARTWAVE.action,
                                   dict(phase=phase, event=key, at=at))

    def event(self, envelope, *, owner, received_at=None, live, human):
        """Project the official schema onto identifiers; ignore text and paths.
        Only an explicitly verified human turn, including its matching Stop,
        may reach this private interaction adapter.
        """
        if live is not True or human is not True or owner != self._owner:
            return {"status":"ignored"}
        envelope=identifiers(envelope)
        if not envelope or envelope["session_id"] != self._session:
            return {"status":"ignored"}
        kind = envelope.get("hook_event_name")
        op = {"UserPromptSubmit":"begin", "Stop":"end", "Interrupt":"cancel"}.get(kind)
        if not op or (op == "end" and envelope.get("stop_hook_active") is not False):
            return {"status":"ignored"}
        key = event_key(self._session, envelope["turn_id"])
        return self._invoke(op, key, self._clock() if received_at is None else received_at)

    def recover(self):
        """The host calls on reconnection. A disabled session never leases work."""
        if not self._engine.plugins.valid(self._permit, self._session):
            return []
        return [self._invoke("resume", key, self._clock()) for key in self._queue.ready()]
