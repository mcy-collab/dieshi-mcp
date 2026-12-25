"""Standalone Hermes plugin for a dedicated read-only profile. No session state."""
ALLOWED = frozenset(('mcp__dieshi__status', 'mcp__dieshi__recall'))
DENY = '叠时核对专用会话，仅允许查阅。此调用未执行，请勿改存其他位置或声称已记住。'


def guard(tool_name=None, **_):
    # Reject even if task identifiers are missing, before recall and across turns.
    if type(tool_name) is not str or tool_name not in ALLOWED:
        return {'action': 'block', 'message': DENY}
    # Never approve on behalf of another policy.


def register(ctx):
    ctx.register_hook('pre_tool_call', guard)
