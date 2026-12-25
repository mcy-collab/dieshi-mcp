"""Prospective synthetic check with pinned scenarios, authored separately from the tuning set."""
from pathlib import Path
import sys
import json
import hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from new_topics import run,LocalBGE
if __name__=="__main__":
    path=Path(__file__).with_suffix(".json")
    r=run(json.loads(path.read_text()),LocalBGE(Path(sys.argv[1]).resolve()))
    r["source"]=hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps(r,indent=2))
