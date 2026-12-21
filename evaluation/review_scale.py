"""Time the host's read-only route with identical inputs and full slot comparison."""
from pathlib import Path
import json
import statistics
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dieshi_trial import MemoryPort
from dieshi_trial.scale import seed
from dieshi_trial.store import initialize
from dieshi_trial.studio import seed_studio, QUESTION

with tempfile.TemporaryDirectory() as tmp:
    db = initialize(Path(tmp)/'synthetic', owner='offline-pilot')
    seed(db, 79993)
    seed_studio(db)
    with db.tx() as c:
        size = c.execute('SELECT count(*) FROM cards').fetchone()[0]
    port = MemoryPort(db, 'scale', 'lab', personal_review=True, limit=4096)
    for q in (QUESTION, '我想自己拿主意，又想有人陪，你觉得我怎么想的？'):
        stats = {'scan': [], 'index': []}
        for lap in range(5):
            packets = []
            for flag in ((True,False) if lap%2 else (False,True)):
                db.indexed = flag
                t = time.perf_counter_ns()
                slot = port.before_reply(q)
                stats['index' if flag else 'scan'].append(round((time.perf_counter_ns()-t)/1e6,3))
                packets.append(slot)
            if packets[0] != packets[1] or 'reference_only' not in slot['block']:
                raise ValueError('slot mismatch or no reference')
        print(json.dumps(dict(cards=size,question=q,identical=True,
            ids=[r['id'] for r in json.loads(slot['block'].split('\n')[1])['references']],
            median_ms={k:statistics.median(v) for k,v in stats.items()},samples_ms=stats),
            ensure_ascii=False),flush=True)
