"""Validate the write reply independently of lastConversationAt."""
from .heartwave import require, revision


def check_write(data, key, initial):
    require(data["ok"] is True and data["event_id"] == key)
    before, after = (revision(data["revision"][k]) for k in ("before", "after"))
    require(after >= before >= initial)
    if data["written"] is True and data["duplicate"] is False:
        require(after > before)
        applied = data["interaction"]["applied"]
        require(type(applied) is bool)
        return after, "written" if applied else "not_applied"
    require(data["written"] is False and data["duplicate"] is True)
    return after, "duplicate"
