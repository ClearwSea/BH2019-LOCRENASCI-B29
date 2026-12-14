"""CN 2.9 Boss roots and validated offline next-period overrides."""
import json
from pathlib import Path
BOSSES=json.loads((Path(__file__).resolve().parents[1]/'fixtures/gm_boss29.json').read_text(encoding='utf8'))['bosses']
BOSS_IDS=frozenset(row['id'] for row in BOSSES)
if len(BOSS_IDS)!=len(BOSSES) or any(len(row['chains'])!=3 or any(not chain or chain[-1]==0 for chain in row['chains']) for row in BOSSES):
    raise ValueError('invalid CN 2.9 boss catalog')

def lineup(value):
    if not isinstance(value,list) or len(value)!=3 or any(type(v) is not int or v not in BOSS_IDS for v in value) or len(set(value))!=3:
        raise ValueError('invalid boss lineup')
    return list(value)

def for_period(state,begin):
    overrides=state.get('gm_exboss_overrides',{})
    if not isinstance(overrides,dict): raise ValueError('invalid boss overrides')
    value=overrides.get(str(begin))
    return None if value is None else lineup(value)
