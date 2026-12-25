"""Hermes-specific wire format. No Hermes import, network or plugin activation."""
from threading import RLock

from .port import MemoryPort, valid_id, ident

TOOLS = frozenset(('patch', 'write_file', 'execute_code', 'apply_patch', 'run_tests', 'build'))


def canonical_counts(usage):
    """Hermes normalizes absent cache buckets to zero. Do not invent a report."""
    if type(usage) is not dict:
        return
    total, output = usage.get('prompt_tokens'), usage.get('output_tokens')
    base, read, write = (usage.get(k) for k in ('input_tokens', 'cache_read_tokens', 'cache_write_tokens'))
    if any(type(n) is not int or n < 0 for n in (base, read, write, total, output)):
        return
    if total != base + read + write:
        return
    return dict(input_tokens=total, output_tokens=output, cached_tokens=read or None)


class HermesBridge:
    """One current turn per explicitly bound session. Never auto-bind a stranger."""
    def __init__(self, port):
        self._lock = RLock()
        self._attached = False
        self._features = (port.warm, port.receipts)
        self.bind(port)

    def _reset(self):
        self._current = self._query_hash = self._block = self._revision = None

    def bind(self, port):
        """Trusted host only. Replace the session without stacking callbacks."""
        with self._lock:
            self._reset()
            self._port = None
            if port is not None and (not isinstance(port, MemoryPort)
                                     or (port.warm, port.receipts) != self._features):
                raise ValueError('incompatible binding')
            self._port = port

    def attach(self, host):
        with self._lock:
            if self._attached:
                raise ValueError('already attached')
            self._attached = True
            try:
                # Explicit compatibility opt-in for old, non-Hermes slot hosts.
                # No silent fallback when middleware is absent.
                self._legacy = getattr(host, 'dieshi_ephemeral_context', False) is True
                if not self._legacy:
                    if not callable(getattr(host, 'register_middleware', None)):
                        self.bind(None)
                        import logging
                        logging.getLogger(__name__).warning('dieshi: no request middleware, use manual lookup')
                        return None
                    host.register_middleware('llm_request', self.request)
                    host.register_hook('post_llm_call', self.finish)
                host.register_hook('pre_llm_call', self.before)
                if self._features[0]:
                    host.register_hook('pre_tool_call', self.tool)
                if self._features[1]:
                    host.register_hook('post_api_request', self.after)
            except Exception:
                self.bind(None)
                raise
        return self

    def before(self, session_id=None, platform=None, task_id=None, turn_id=None,
               user_message=None, dieshi_slot=None, **ignored):
        with self._lock:
            p = self._port
            if p is None or session_id != p.session:
                return
            self._reset()
            if not p.matches(session_id, platform):
                return
            if valid_id(task_id, 512) and valid_id(turn_id, 1024):
                self._current = (task_id, turn_id)
            if not self._legacy:
                # A returned context may be persisted in api_content and replayed.
                # Record only the digest. Wait for the matching outbound request.
                if self._current and p._valid(user_message):
                    self._query_hash = ident(user_message)
                return
            slot = dieshi_slot
            live = (task_id is None and turn_id is None and type(slot) is dict
                    and slot.get('session') == p.session and slot.get('platform') == p.platform
                    and slot.get('home') == str(p.db.home))
            visible = None
            if live:
                if slot.get('visible') is True:
                    visible = slot.get('block')
                slot.update(block='', visible=False, action='clear')
            result = p.turn(user_message, visible)
            if live:
                slot.update(result)
            if result['action'] == 'replace' and result['block']:
                return {'context': result['block']}

    def request(self, request=None, session_id=None, platform=None, task_id=None, turn_id=None, **ignored):
        """Copy-on-write. Support text chat messages only, never system prompts."""
        with self._lock:
            p = self._port
            if (not self._query_hash or not p or not p.matches(session_id, platform)
                    or self._current != (task_id, turn_id) or type(request) is not dict):
                return
            messages = request.get('messages')
            if type(messages) is not list:
                return
            for index in reversed(range(len(messages))):
                row = messages[index]
                if type(row) is not dict:
                    return
                if row.get('role') == 'user':
                    break
            else:
                return
            text = row.get('content')
            if not p._valid(text) or ident(text) != self._query_hash:
                return
            # Never keep a prior response block after an owner decision.
            with p.db.tx() as c:
                revision = c.execute("SELECT MAX(seq) FROM log").fetchone()[0]
            if self._block is None or self._revision != revision:
                self._revision = revision
                self._block = p.turn(text)['block']
            if self._block:
                updated = messages.copy()
                updated[index] = dict(row, content=text + '\n\n' + self._block)
                return {'request': dict(request, messages=updated)}

    def finish(self, session_id=None, task_id=None, turn_id=None, **ignored):
        with self._lock:
            if self._port and self._port.session == session_id and self._current == (task_id, turn_id):
                self._reset()

    def tool(self, session_id=None, task_id=None, turn_id=None, tool_name=None,
             tool_call_id=None, **kwargs):
        # pre_tool_call lacks platform. Require the exact trusted turn instead.
        # Always return None: a memory event must never approve or veto tools.
        with self._lock:
            p = self._port
            if (p is None or not p.matches(session_id, kwargs.get('platform', p.platform))
                    or self._current != (task_id, turn_id)
                    or type(tool_name) is not str or tool_name not in TOOLS):
                return
            p.engineering_event(**p.binding, event_id=tool_call_id)

    def after(self, session_id=None, platform=None, task_id=None, turn_id=None,
              api_request_id=None, usage=None, **ignored):
        with self._lock:
            p = self._port
            if (p is None or not p.matches(session_id, platform)
                    or self._current != (task_id, turn_id)):
                return
            counts = canonical_counts(usage)
            if counts:
                p.receipt(**p.binding, request_id=api_request_id, **counts)
