"""JP 2.9 MechData. Recycle costs are coins, outputs are material 5400."""
import json
from pathlib import Path

# MechPaper_Info1/3/4/5 list model families. Each model has four MechData
# variants. Their original weights are unknown, so sample uniformly offline.
PAPER_FAMILIES = {
    1: {1, 3, 8, 9, 11, 12, 15, 16, 5, 7},
    3: {4, 6, 10, 14, 17, 2, 13},
    4: {19, 20, 21, 22, 8, 9},
    5: {7, 13, 18, 10, 15, 16, 17},
}

RECIPES = {int(k): tuple(v) for k,v in json.loads(
    (Path(__file__).resolve().parents[1]/'fixtures/mecha67.json').read_bytes()).items()}


def instance(state, ident):
    # JP sends instance UIDs. Older local saves can have a template in a port.
    owned = state.get('mechas', [])
    item = next((x for x in owned if x['unique_id']==ident), None)
    if item is not None:
        return item
    matches = [x for x in owned if x['id']==ident]
    if len(matches)==1:
        return matches[0]
    return None


def disjoin(state, ids, limit):
    owned = state.get('mechas', [])
    removed = [x for x in owned if x['unique_id'] in ids]
    if {x['unique_id'] for x in removed} != set(ids) or len(removed)!=len(ids):
        raise ValueError('unknown mecha')
    remaining = [x for x in owned if x['unique_id'] not in ids]
    cost = count = 0
    for item in removed:
        if item['id'] not in RECIPES or item.get('is_protected'):
            raise ValueError('invalid mecha')
        _,price,num = RECIPES[item['id']]
        cost += price
        count += num
    stack = next((m for m in state['materials'] if m['id']==5400), None)
    if state['main']['scoin'] < cost or (stack or {}).get('num',0)+count > limit:
        raise ValueError('mecha recycle capacity or cost')

    # A duplicate-resolution dialog may discard the previously equipped variant.
    # Transfer references only when there is exactly one surviving equivalent.
    def rebind(ref, key):
        ident = ref.get(key)
        old = instance(state, ident)
        if not old or old['unique_id'] not in ids:
            return
        choices = [x['unique_id'] for x in remaining if x['id'] in RECIPES
                   and RECIPES[x['id']][0]==RECIPES[old['id']][0]]
        if len(choices)!=1:
            raise ValueError('mecha in use')
        ref[key] = choices[0]

    ow = state.get('openworld', {})
    for port in ow.get('mecha_ports', []):
        rebind(port, 'mecha_id')
    used = [p['mecha_id'] for p in ow.get('mecha_ports', []) if p.get('mecha_id')]
    if len(set(used)) != len(used):
        raise ValueError('duplicate mecha port')
    for team in ow.get('mecha_teams', []):
        members = team.get('mecha_list', [])
        for member in members:
            rebind(member, 'mecha_unique_id')
        used = [m['mecha_unique_id'] for m in members if m.get('mecha_unique_id')]
        if len(set(used))!=len(used):
            raise ValueError('duplicate team member')
    state['last_mecha_uid'] = max([state.get('last_mecha_uid', 0), *ids])
    state['mechas'] = remaining
    state['main']['scoin'] -= cost
    if stack is None:
        state['materials'].append({'id':5400, 'num':count})
    else:
        stack['num'] += count
