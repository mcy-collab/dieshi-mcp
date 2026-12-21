"""Portable offline recall. The optional native entry point is explicitly bound."""
import os


def _asset(name):
    # Older zipimport loaders set package metadata only after module init.
    # Load fixed bundled names relative to this package, never the caller's cwd.
    return __loader__.get_data(os.path.join(os.path.dirname(__file__), name))


from .store import Store
from .port import MemoryPort, ident, valid_id


def register(ctx, *, config=None, student=None):
    from .hermes import HermesBridge
    env = os.environ if config is None else config
    root = env.get('DIESHI_TRIAL_HOME')
    session = env.get('DIESHI_TRIAL_SESSION')
    platform = env.get('DIESHI_TRIAL_PLATFORM', 'cli')
    if not (root and os.path.isabs(root) and valid_id(session) and valid_id(platform)):
        return
    db = Store(root)
    def enabled(key):
        return env.get('DIESHI_TRIAL_' + key) == '1'
    # Never choose a model, executable or session from incoming chat text.
    learn = callable(student) and enabled('LEARN') and db.scope == 'private'
    if (learn or enabled('RECEIPTS')) and (db.owner != 'offline-pilot' or db.scope != 'private'):
        return
    port = MemoryPort(db, session, platform, student=student if learn else None,
                      warm=enabled('WARM'), capture=enabled('CAPTURE'),
                      limit=int(env.get('DIESHI_TRIAL_BYTES', '1200')),
                      metrics=enabled('METRICS'), receipts=enabled('RECEIPTS'))
    return HermesBridge(port).attach(ctx)
