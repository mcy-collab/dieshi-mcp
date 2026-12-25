"""Synchronous, host-owned extension registry. No plugin loader or ambient rights.

The host provides trusted implementations directly. Catalog entries are data;
they can never name an executable, filesystem location, import, token or URL.
The registry is not an OS sandbox for arbitrary third-party Python.
"""
from dataclasses import dataclass
import re
import secrets
from threading import RLock

from .ledger import opaque, require


@dataclass(frozen=True)
class Manifest:
    id: str
    version: str
    name: str
    description: str
    access: str
    scope: str
    permissions: tuple
    action: str
    fields: tuple

    def __post_init__(self):
        require(bool(re.fullmatch(r"[a-z][a-z0-9.-]{2,62}", self.id)))
        require(bool(re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", self.version)))
        require(self.scope in ("current-conversation", "private", "work"))
        require(self.access in ("read", "write"))
        require(type(self.permissions) is tuple and len(set(self.permissions)) == len(self.permissions) > 0)
        require(type(self.fields) is tuple and len(set(self.fields)) == len(self.fields))
        for value in self.permissions + self.fields + (self.action,):
            opaque(value)
        require(not set(self.fields).intersection(("token","url","owner","permissions","root","command","scope")))

    def card(self):
        return dict(manifestVersion=1, id=self.id, version=self.version, name=self.name,
                    description=self.description, access=self.access, scope=self.scope,
                    permissions=list(self.permissions), action=self.action, defaultEnabled=False,
                    input={"type":"object","required":list(self.fields),"additionalProperties":False},
                    output={"type":"object"},
                    distribution={"kind":"bundled","containsExecutable":False})


@dataclass(frozen=True)
class Permit:
    plugin: str
    generation: str
    session: str
    ticket: str


class _Slots:
    """Trusted stateful callbacks keyed by the host session, never by arguments."""
    def __init__(self):
        self.handlers = {}

    def revoke(self, session):
        selected = tuple(self.handlers.values()) if session is None else (self.handlers.get(session),)
        for handler in selected:
            if handler is not None:
                _revoke(handler, session)


class Registry:
    """One trusted binding. Installation, selection and invocation are distinct."""
    def __init__(self, *, owner, scope, approved):
        self.owner = opaque(owner)
        require(scope in ("work", "private"))
        self.scope = scope
        self._catalog = {(m.id, m.version):m for m in approved}
        require(len(self._catalog) == len(approved))
        self._installed = {}
        self._permissions = {}
        self._lock = RLock()
        self._epoch = 0

    @property
    def epoch(self):
        with self._lock:
            return self._epoch

    def catalog(self):
        return dict(schemaVersion=1, catalogId="dieshi-builtins",
                    plugins=[m.card() for m in self._catalog.values()])

    def status(self, session):
        opaque(session)
        with self._lock:
            return [dict(id=m.id, version=m.version, enabled=(m.id,session) in self._permissions,
                         permissions=list(m.permissions)) for m,_,_ in self._installed.values()]

    def _drop(self, name):
        self._permissions = {k:v for k,v in self._permissions.items() if k[0] != name}
        self._epoch += 1
        return self._installed.pop(name, None)

    def install(self, manifest, handler, *, replace=False):
        require(type(manifest) is Manifest and self._catalog.get((manifest.id,manifest.version)) == manifest)
        require(callable(handler) and manifest.scope in ("current-conversation", self.scope))
        require(type(replace) is bool)
        with self._lock:
            require((manifest.id in self._installed) == replace)
            old = self._drop(manifest.id)
            generation = secrets.token_hex(16)
            self._installed[manifest.id] = (manifest, handler, generation)
        if old:
            _revoke(old[1], None)
        return generation

    def attach(self, manifest, handler, *, session):
        """Bind state for one window without replacing any other installation."""
        opaque(session)
        require(type(manifest) is Manifest and self._catalog.get((manifest.id,manifest.version)) == manifest)
        require(callable(handler) and manifest.scope in ("current-conversation", self.scope))
        with self._lock:
            name = manifest.id
            if name not in self._installed:
                self._installed[name] = (manifest, _Slots(), secrets.token_hex(16))
            m, slots, generation = self._installed[name]
            require(m == manifest and isinstance(slots, _Slots))
            require(session not in slots.handlers and (name,session) not in self._permissions)
            slots.handlers[session] = handler
            self._epoch += 1
            return generation

    def remove(self, name):
        with self._lock:
            require(name in self._installed)
            item = self._drop(name)
        _revoke(item[1], None)

    def enable(self, name, *, session, permissions, version):
        opaque(session)
        with self._lock:
            require(name in self._installed)
            manifest, handler, gen = self._installed[name]
            require(not isinstance(handler, _Slots) or session in handler.handlers)
            require(manifest.version == version and type(permissions) is tuple
                    and permissions == manifest.permissions)
            old = self._permissions.get((name,session))
            if old:
                return old
            grant = Permit(name, gen, session, secrets.token_hex(16))
            self._permissions[name,session] = grant
            self._epoch += 1
            return grant

    def disable(self, name, *, session):
        with self._lock:
            require(name in self._installed)
            handler = self._installed[name][1]
            self._permissions.pop((name, session), None)
            if isinstance(handler, _Slots):
                handler = handler.handlers.pop(session, None)
            self._epoch += 1
        _revoke(handler, session)

    def close_session(self, session):
        with self._lock:
            names = [pid for pid, s in self._permissions if s == session]
        for name in names:
            self.disable(name, session=session)

    def valid(self, permit, session):
        with self._lock:
            return (type(permit) is Permit and permit.session == session
                    and self._permissions.get((permit.plugin, session)) is permit
                    and self._installed[permit.plugin][2] == permit.generation)

    def invoke(self, permit, *, session, action, data):
        def current():
            return self.valid(permit, session)
        with self._lock:
            if not current():
                return {"status": "disabled"}
            manifest, impl, _ = self._installed[permit.plugin]
            if isinstance(impl, _Slots):
                impl = impl.handlers[session]
            require(action == manifest.action and type(data) is dict and set(data) == set(manifest.fields))
            require(all(type(x) in (str,int,bool,float) for x in data.values()))
        try:
            result = impl(dict(data), current)
        except Exception:
            return {"status":"unavailable"}
        if not current():
            return {"status":"revoked"}
        require(type(result) is dict)
        return result


def _revoke(impl, session):
    callback = getattr(impl, "revoke", None)
    if callback:
        callback(session)
