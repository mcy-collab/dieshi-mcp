"""Compatibility facade for the private offline exercise."""
from .logic import check
from .port import MemoryPort


class Companion(MemoryPort):
    def __init__(self, db, session, platform, *, student=None, warm=False, capture=False, limit=1200):
        check(db.owner == 'offline-pilot' and db.scope == 'private')
        super().__init__(db, session, platform, student=student, warm=warm, capture=capture,
                         limit=limit, metrics=True, receipts=True)

    def attach(self, host):
        """Legacy helper for Hermes. Other hosts call MemoryPort directly."""
        from .hermes import HermesBridge
        HermesBridge(self).attach(host)
        return self.receipt
