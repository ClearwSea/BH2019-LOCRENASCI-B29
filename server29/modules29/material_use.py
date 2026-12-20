"""JP 2.9 bag use. Group numbers are not RewardData ids."""
import json
import secrets
from copy import deepcopy
from pathlib import Path

from modules29 import battle_stage, missions_mail, home, home_full
from modules29.presets_gm import replace_state

DATA = json.loads((Path(__file__).resolve().parents[1]/'fixtures/material_use29.json').read_bytes())
RULES = {int(k): v for k, v in DATA['rules'].items()}

# Guaranteed exchanges from MaterialDetail. Random pools below are local policy,
# not recovered rates. Duplicate choices encode weights. Unknown pools stay intact.
FIXED = {
    5415: [(4,2400),(5,300)], 5416: [(5,4200)], 5417: [(5,1400),(3101,11)],
    5418: [(5,1000),(3101,5)], **{k: [(5,540),(3101,3)] for k in (5419,5420,5421)},
    3123: [(3110,1)], 7242: [(3108,40)], 7243: [(3108,100)],
}
POOLS = {
    3102: (10204,10204,10204,10212), 3121: tuple(range(3113,3121)),
    7084: (902,9010,1006,1007,1008), 7085: (130609,130363),
    7086: (130190,130194,130198,130202,130206,130210,130214),
    7166: (4003,4007,4011), 7167: (4004,4008,4012), 7168: (1006,1007,1008,3003,3007),
    8401: (8302,8303,8002,8202), 8402: (8102,8101,8001), 8403: (10212,10304),
}


def drops(mid):
    if mid in FIXED:
        return FIXED[mid]
    if mid in POOLS:
        count = 2 if mid in (7166,7167) and secrets.randbelow(10) == 0 else 1
        return [(secrets.choice(POOLS[mid]), count)]
    if mid == 3124:
        return [(3122, 2 + secrets.randbelow(4))]
    if mid == 7079:
        return [secrets.choice(((30649,1),(20368,1),(4012,2),(3008,2)))]
    if mid == 7080:
        return [secrets.choice(((30609,1),(20306,1)) if secrets.randbelow(10)==0 else ((130609,1),(4008,2)))]
    if mid == 7087:
        return [(130707,1 + secrets.randbelow(3))]
    if mid == 7484:
        return [(9101,40)] + ([(secrets.choice((9003,9004)),1)] if secrets.randbelow(5)==0 else [])
    if 7213 <= mid <= 7216:
        return [(base+mid-7213,1) for base in (4001,4005,4009)]
    if mid == 7071:
        return [(base+i,n) for base in (4000,4004,4008) for i,n in ((3,5),(4,2))]
    if mid in (7018,7021,7075,7076,7077):
        stars = {7018:(3,),7021:(4,),7075:(3,4),7076:(2,3),7077:(3,4)}[mid]
        result = [(secrets.choice((4000,4004,4008))+secrets.choice(stars),1)]
        if mid in (7018,7021):
            result.append((7026 if mid==7018 else 7027,1))
        return result
    raise ValueError('unresolved drop group')


def roll(mid, row, option):
    kind, params = row['useType'], row['paraStr']
    if kind == 2:
        return {'items': [(i,0,n) for i,n in drops(mid)]}
    if kind in (1,10):
        rid, = params
    elif kind == 11 and str(option) in params:
        rid = str(option)
    elif kind in (3,12):
        pool = [tuple(map(int, pair.split(':'))) for pair in params]
        if any(w <= 0 for _,w in pool):
            raise ValueError('weight')
        ticket = secrets.randbelow(sum(w for _,w in pool))
        for ident, weight in pool:
            ticket -= weight
            if ticket < 0:
                rid = str(ident)
                break
    else:
        raise ValueError('unresolved use or invalid option')
    return DATA['rewards'][rid]


def grant(state, reward, c, catalog):
    spec = {k:v for k,v in reward.items() if k != 'items'}
    items = []
    furniture = b''
    for ident, level, count in reward['items']:
        kind = battle_stage._classify_item(ident)
        if str(ident) in home_full.DORM_CATALOG['furniture']:
            dorm = state.setdefault('dormitory', {})
            cap = home.HOME_RULES['furniture_keep_limits'].get(str(ident)) or 0xffffffff
            if home_full._furniture_count(dorm, ident) + count > cap:
                raise ValueError('material limit')
            depot = dorm.setdefault('depot', {})
            depot[str(ident)] = depot.get(str(ident),0) + count
            got = dorm.setdefault('furniture_id_list', [])
            if ident not in got:
                got.append(ident)
            furniture += c.field(7,c.field(1,ident)+c.field(2,1)+c.field(3,count))
            continue
        if not kind and 50000 <= ident < 60000:
            if any(ident in a.get('dress_list',[]) for a in state['avatars']):
                raise ValueError('already owned')
            kind = 'dress'
        item = dict(kind=kind,id=ident,count=count)
        if kind in ('weapon','stigmata'):
            item['level'] = level or 1
        items.append(item)
    wire = missions_mail.grant_reward(state, dict(spec,items=items), catalog, c) + furniture
    if not wire:
        raise ValueError('empty reward')
    return wire


def use(save, body, c, catalog):
    mid = num = 0
    def reply(code, payload=b''):
        return 252, c.field(1,code)+payload+c.field(4,mid)+c.field(5,num), code
    try:
        req = c.decode(body)
        if set(req)-{1,2,3,4} or any(len(v)!=1 or type(v[0]) is not int or not 0<=v[0]<=0xffffffff for v in req.values()):
            return reply(1)
        mid, num = req.get(1,[0])[0], req.get(2,[1])[0]
        option = req.get(3,[0])[0]
        row = RULES.get(mid)
        if not row or req.get(4,[0])[0] or (row['useType']!=11 and option):
            return reply(1)
        if row['EventID']:
            return reply(8)
        if not 1 <= num <= max(row['MultiUse'],1):
            return reply(16)
        if row['useType'] == 6:
            if num != 1:
                return reply(16)
            rc, _ = battle_stage.activate_trial(save, battle_stage.TRIAL_SAMPLES.get(mid))
            return reply({0: 0, 2: 11, 3: 2, 5: 12}.get(rc, 1))
        with save.lock:
            state = deepcopy(save.reload())
            level = state['main']['level']
            if level < row['useMin'] or (row['useMax'] and level > row['useMax']):
                return reply(7)
            stack = [a for a in state['materials'] if a['id']==mid]
            if len(stack)!=1 or stack[0]['num'] < num:
                return reply(2)
            stack[0]['num'] -= num
            payload = bytearray()
            for _ in range(num):
                reward = roll(mid,row,option)
                aggregate = row['useType']==1 and num>1 and not reward['items']
                if aggregate:
                    reward = {k:v*num for k,v in reward.items()}
                wire = grant(state,reward,c,catalog)
                if row['useType']==2:
                    for i,lv,n in reward['items']:
                        payload.extend(c.field(3,battle_stage._encode_drop_item(dict(item_id=i,num=n,level=lv),c)))
                else:
                    payload.extend(c.field(2,wire))
                if aggregate:
                    break
            result = reply(0,bytes(payload))
            replace_state(save,state)
            return result
    except (ValueError,KeyError,TypeError,IndexError,OverflowError) as exc:
        return reply({'material limit':4,'fragment limit':5,'equipment limit':3}.get(str(exc),1))
