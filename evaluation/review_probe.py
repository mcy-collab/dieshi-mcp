"""Measure actual memory calls and the final slot, with one synthetic store."""
import inspect
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dieshi_trial.port import MemoryPort
from dieshi_trial.runtime import Runtime
from dieshi_trial.store import initialize
from dieshi_trial.studio import seed_studio


def measure(db, cases, enabled):
    port = MemoryPort(db, 'fixture', 'probe', **({'personal_review': True} if enabled else {}))
    runtime = Runtime(port)
    rows = []
    for group, questions in cases.items():
        for q in questions:
            for path in ('before_reply', 'runtime', 'forced'):
                with patch.object(db, 'recall', wraps=db.recall) as spy:
                    if path == 'before_reply':
                        packet = port.before_reply(q)
                    else:
                        event = ('opt' if enabled else 'base') + str(len(rows))
                        packet = runtime.request([dict(role='user', content=q)], event=event,
                            need=True if path == 'forced' else None, **port.binding)
                block = packet['block']
                result = json.loads(block.split('\n',1)[1]) if '\n{' in block else {}
                refs = result.get('references', []) + result.get('facts', [])
                ids = sorted([item['id'],item['rev']] for item in refs)
                ok = (not block and not spy.called) if group == 'exclude' else (
                    spy.call_count == 1 and ids == [[i,2] for i in range(1,5)]
                    and result.get('decision') == 'reference_only')
                rows.append(dict(group=group, q=q, path=path, calls=spy.call_count,
                                 route=packet.get('route'), action=packet['action'], records=ids,
                                 bytes=len(block.encode()), ok=ok))
    return rows


if __name__ == '__main__':
    filename = 'paraphrases.json' if sys.argv[1:] == ['--extra'] else 'review_cases.json'
    cases = json.loads(Path(__file__).with_name(filename).read_text())
    with TemporaryDirectory() as tmp:
        db = initialize(Path(tmp)/'trial',owner='offline-pilot')
        seed_studio(db)
        runs = {'off': measure(db,cases,False)}
        if 'personal_review' in inspect.signature(MemoryPort).parameters:
            runs['on'] = measure(db,cases,True)
        print(json.dumps(runs, ensure_ascii=False, indent=2))
