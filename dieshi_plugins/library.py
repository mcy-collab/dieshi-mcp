"""Explicit extensions to the compatibility store.

Imports stay here. Using the kernel or an unrelated plugin does not initialize
the RC37 classifier, a course, a model, a journal, or any of their assets.
"""
from dieshi_core.extensions import Manifest
from dieshi_core.ledger import require, suppressed

_MODES = {
    "perspective": ("交叉视角", "只查已授权的视角交集。", "查交叉："),
    "course": ("小机补习班", "只查已确认教材，不发送模型请求。", "查书架："),
    "practice": ("学习方法", "只读已核对的学习方法。", "找方法："),
    "reading": ("资料阅读", "在已批准的文档内找依据。", "查文档："),
    "story": ("作品查阅", "查找虚构内容，不能据此推断现实。", "查作品："),
    "reflection": ("个人回顾", "仅在明确回顾时，核对已批准的资料。", None),
}
LIBRARY = tuple(Manifest("dieshi."+key, "1.0.0", name, description,
                         "read", "private", ("library."+key+".read",), "query-"+key, ("query",))
                for key, (name, description, prefix) in _MODES.items())


def bind(manifest, vault):
    require(manifest in LIBRARY and vault.scope == "private")
    key = manifest.id.split(".")[1]
    prefix = _MODES[key][2]

    def run(data, active):
        query = data["query"]
        if not active() or suppressed(query) or len(query) > 160 or "：" in query:
            return dict(status="skip")
        from dieshi_trial.store import Store
        from dieshi_trial.budget import deliver
        from dieshi_trial.review import route
        revision = vault.checkpoint()
        db = Store(vault.home)
        require(db.owner == vault.owner and db.scope == vault.scope)
        if prefix is None:
            if route(query) is not True:
                return dict(status="skip")
            value = db.recall(query, _review=True)
        else:
            value = db.recall(prefix+query)
        if value.get("route") == "ledger" or vault.checkpoint() != revision or not active():
            return dict(status="stale")
        packet = deliver(value, 1200)
        return dict(status=value["state"], block=packet["block"])
    return run
