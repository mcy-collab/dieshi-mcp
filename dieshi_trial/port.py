"""Model-independent API. Only trusted application code constructs a binding."""
import hashlib
import json
import logging
import re

from .budget import deliver, meter, totals, usage
from .logic import STRICT, check

log = logging.getLogger(__name__)


def ident(s):
    return hashlib.sha256(s.encode('utf8')).hexdigest()


def session_key(platform, session):
    return ident(json.dumps([platform, session], separators=(',', ':')))


def valid_id(value, size=150):
    return type(value) is str and 0 < len(value) <= size and bool(value.strip())


class MemoryPort:
    """One trusted host + session per instance. Never infer identity from text.

    Choose manual lookup when the host cannot discard old context. For a
    request-local prompt use turn(message). Only a replaceable slot with
    verified current contents can supply visible. No host hook names here.
    """
    def __init__(self, db, session, platform, *, student=None, warm=False,
                 capture=False, limit=1200, metrics=False, receipts=False):
        check(valid_id(session) and valid_id(platform))
        check(all(type(x) is bool for x in (warm, capture, metrics, receipts)))
        check(type(limit) is int and 0 <= limit <= 8192)
        check(student is None or callable(student))
        if student is not None or receipts:
            check(db.owner == 'offline-pilot' and db.scope == 'private')
        self.db = db
        self.session = session
        self.platform = platform
        self.key = session_key(platform, session)
        self.warm = warm and db.scope == 'private'
        self.capture = capture
        self.student = student
        self.limit = limit
        self.metrics = metrics
        self.receipts = receipts and metrics

    @property
    def binding(self):
        return dict(session_id=self.session, platform=self.platform)

    def matches(self, session_id, platform):
        return session_id == self.session and platform == self.platform

    def lookup(self, message):
        """Explicit lookup only. No observation, lesson, tone or meter writes."""
        if not self._valid(message):
            return ''
        return deliver(self.db.recall(message), self.limit)['block']

    @staticmethod
    def _valid(message):
        return type(message) is str and bool(message.strip()) and len(message) <= 1200 and '\n' not in message and '\r' not in message

    def before_reply(self, message, *, need=None, sufficient=False, visible=None):
        """Optional read-only host hook, used *instead of* turn. Never replay history."""
        from .adaptive import denied
        from .logic import blocked, identifier_query
        clear = dict(action='clear', block='')
        if (not self._valid(message) or sufficient is not False or
                (need is not None and need is not True)):
            return clear
        try:
            if blocked(message) or denied(message) or re.search(
                    r'勿查|不查|关闭记忆|别.{0,4}调用|无需.{0,3}记忆', message):
                return clear
            if need is None and not identifier_query(message) and not re.search(
                    r'还记得|上次|上回|之前|先前|以前|昨天|前天|上周|说好|约好|老规矩|'
                    r'原来那|按惯例|照旧|接着上|我(?:的偏好|喜欢什么|不喜欢什么)|'
                    r'^(?:查事件|查资料|查作品|查文档|沿线找|找方法|查书架)：', message):
                return clear
            packet = deliver(self.db.recall(message), self.limit, visible)
            return dict(action=packet['action'], block=packet['block'])
        except Exception:
            log.warning('dieshi: optional lookup skipped')
            return clear

    def turn(self, message, visible=None, *, interaction='auto'):
        clear = dict(action='clear', block='')
        if not self._valid(message):
            return clear
        try:
            packet = self._prepare(message, visible, interaction)
        except Exception:
            log.warning('dieshi: turn skipped')
            return clear
        if self.metrics:
            try:
                meter(self.db, packet)
            except Exception:
                log.warning('dieshi: metrics skipped')
        return dict(action=packet['action'], block=packet['block'])

    def _prepare(self, message, visible, interaction):
        quiet = bool(re.search(
            r'勿扰|先安静|专注模式|工作模式|别打扰|不要打扰|'
            r'(?:先别|别|不要|不用|停止|暂停|取消|不想).{0,6}(?:亲亲|撒娇|亲密|提醒|打扰|哄我|腻歪|聊天)', message))
        if self.warm and quiet:
            self.db.tone_window(self.key, quiet=True)
        learn = (self.student is not None and not quiet and len(message) <= 120
                 and not STRICT.search(message))
        lesson = {} if learn else None
        result = self.db.recall(message, session=self.key, warm=self.warm and not quiet,
                                _lesson=lesson, _interaction=interaction)
        if lesson:
            from .courses import rehearse
            topic = message[4:].strip() if message.startswith('查书架：') else message
            try:
                info = rehearse(self.db, topic, self.student, byte_limit=min(1600, self.limit),
                                _first=lesson)
            except Exception:
                log.warning('dieshi: practice skipped')
                return deliver({'state':'skip'}, self.limit, visible)
            # If the source changed while the student was working, never
            # deliver the snapshot captured before the callback.
            if info.get('status') == 'pending':
                result = dict(result, learning='复述已送交待核，当前只引用教材。')
            elif info.get('status') not in ('retry','exhausted','budget'):
                return deliver({'state':'skip'}, self.limit, visible)
        if self.capture and len(message) <= 500 and result['state'] != 'skip':
            if self.db.observe(message)['status'] == 'pending':
                result = {'state': 'pending'}
        packet = deliver(result, self.limit, visible)
        if (self.warm and result.get('tone') and not packet['limited'] and packet['block']
                and not self.db.tone_window(self.key, expected=result['tone'])):
            result.pop('tone')
            packet = deliver(result, self.limit, visible)
        return packet

    def engineering_event(self, *, session_id, platform, event_id):
        """Adapters classify their own tools. Never forward arguments or outputs."""
        if self.warm and self.matches(session_id, platform) and valid_id(event_id, 512):
            try:
                self.db.event(self.key, ident(event_id))
            except Exception:
                log.warning('dieshi: event skipped')

    def receipt(self, *, session_id=None, platform=None, request_id=None, input_tokens=None,
                output_tokens=None, cached_tokens=None, **ignored):
        """input_tokens is total prompt including cache reads and writes."""
        if not self.receipts or not self.matches(session_id, platform) or not valid_id(request_id, 1024):
            return
        try:
            key = ident(json.dumps([platform, session_id, request_id], separators=(',', ':')))
            return usage(self.db, key, input_tokens, output_tokens, cached_tokens)
        except Exception:
            log.warning('dieshi: invalid usage')

    def report(self):
        return totals(self.db)
