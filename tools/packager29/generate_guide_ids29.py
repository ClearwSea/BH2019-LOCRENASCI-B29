"""Generate the immutable CN 2.9 guide ID union from its actual CAB."""
import argparse, hashlib, json, sys
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--cab', type=Path, required=True)
p.add_argument('--unitypy-path', type=Path, required=True)
p.add_argument('--table29-path', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
sys.path[:0] = [str(a.unitypy_path), str(a.table29_path)]
from table29 import read_tables
keys = {'TutorialData':'id', 'StageTutorialData':'tutorialId', 'CgData':'CgID', 'TutorialStepData':'id'}
tables = read_tables(a.cab, set(keys))
ids = {name: sorted({r[key] for r in tables[name] if type(r[key]) is int and r[key] > 0}) for name,key in keys.items()}
result = {'source': 'CN 2.9 v29-excel.cab', 'cab_sha256': hashlib.sha256(a.cab.read_bytes()).hexdigest(), 'tables': sorted(keys), 'ids': sorted(set().union(*map(set, ids.values())))}
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8', newline='\r\n')
print({k:len(v) for k,v in ids.items()}, 'union',len(result['ids']))
