"""2.9 equipment forging. Server owns the recipe and grants no daily quota."""
from modules29.resource_recovery import equipment_limit
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from modules29 import avatar_equip, home_full, story_missions
from modules29.presets_gm import replace_state

DATA = json.loads((Path(__file__).resolve().parents[1]/'fixtures/forge29.json').read_bytes())
RECIPES = {r['ForgeId']:r for r in DATA['recipes']}
INVENTORY = {3:'weapons',4:'stigmata'}


def query(save, body, c, catalog):
    # Stable local schedule. Omit has_forge_list because there are no quotas.
    return 1956, c.field(1,0)+c.field(2,1)+b''.join(c.field(4,i) for i in sorted(RECIPES)), 0


class Reject(Exception):
    pass


def ingredients(state, raw, c):
    envelope = c.decode(raw)
    if set(envelope)!={1}:
        raise Reject(15)
    equipped = {a.get(k) for a in state['avatars'] for k in avatar_equip.SLOTS.values()}
    costs = Counter()
    used = set()
    for entry in envelope[1]:
        if not isinstance(entry,bytes):
            raise Reject(1)
        fields = c.decode(entry)
        if not {1,2}<=fields.keys()<={1,2,3} or any(
                len(v)!=1 or type(v[0]) is not int or not 0<v[0]<=0xffffffff for v in fields.values()):
            raise Reject(1)
        kind, ident, count = fields[1][0],fields[2][0],fields.get(3,[1])[0]
        if (kind,ident) in used:
            raise Reject(6)
        used.add((kind,ident))
        if kind==1:
            costs[ident,0] += count
            continue
        if kind not in INVENTORY or count!=1:
            raise Reject(14)
        inventory = state[INVENTORY[kind]]
        item = next((i for i in inventory if i['unique_id']==ident),None)
        if item is None:
            raise Reject(4)
        if ident in equipped:
            raise Reject(5)
        if item.get('is_protected') or item.get('wait_select_rune_list'):
            raise Reject(7)
        if kind==3 and str(item['id']) in home_full.GRANDKEY_CATALOG['weapon_to_main']:
            raise Reject(11)
        try:
            avatar_equip._check_training(state,kind,ident)
        except ValueError:
            raise Reject(12)
        costs[item['id'],item['level']] += 1
        inventory.remove(item)
        if kind==4:
            state.get('stigmata_affixes',{}).pop(str(ident),None)
    return costs


def create(save,body,c,catalog):
    fid = 0
    def reply(rc):
        return 1958,c.field(1,rc)+c.field(2,fid),rc
    try:
        req = c.decode(body)
        if set(req)!={1,2} or len(req[1])!=1 or len(req[2])!=1 or type(req[1][0]) is not int or not isinstance(req[2][0],bytes):
            return reply(1)
        r = RECIPES[req[1][0]]
        fid = r['ForgeId']
        with save.lock:
            state = deepcopy(save.reload())
            if not max(9,r['MinLevel'])<=state['main']['level']<=r['MaxLevel']:
                return reply(2)
            uid = 1 + max((a['unique_id'] for key in INVENTORY.values() for a in state[key]),default=0)
            capacity = equipment_limit(state)
            supplied = ingredients(state, req[2][0], c)
            expected = Counter()
            for row in r['ForgeParaStr']:
                expected[row['itemMetaID'],row['itemLevel']] += row['itemNum']
            if supplied-expected:
                return reply(14)
            if expected-supplied:
                return reply(15)
            pending = Counter({i:n for (i,lv),n in expected.items() if lv==0})
            if r['CurrencyId']:
                pending[r['CurrencyId']] += r['CurrencyCost']
            for mid, n in pending.items():
                stacks = [m for m in state['materials'] if m['id']==mid]
                if len(stacks)!=1 or stacks[0]['num']<n:
                    return reply(13 if mid==r['CurrencyId'] else 4)
                stacks[0]['num'] -= n
            if uid>0xffffffff or sum(len(state[k]) for k in INVENTORY.values())>=capacity:
                return reply(1)
            target = r['TargetId']
            kind = DATA['family'][str(target)][0]
            state[INVENTORY[kind]].append(dict(id=target,unique_id=uid,level=r['TargetInitLevel'],exp=0))
            story_missions.record_event(state,213,target,1)
            replace_state(save,state)
            return reply(0)
    except Reject as exc:
        return reply(exc.args[0])
    except (TypeError,ValueError,IndexError,KeyError,OverflowError):
        return reply(1)
