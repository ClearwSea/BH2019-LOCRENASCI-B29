"""Local economy. Pool composition and friend cost are local policy, not historic rates."""
from modules29.resource_recovery import equipment_limit
import json
import secrets
import time
from copy import deepcopy
from modules29.gacha_display import display
from modules29 import supply_rotation
from pathlib import Path

CONFIG = json.loads((Path(__file__).resolve().parents[1] / 'fixtures' / 'economy_catalog.json').read_text(encoding='utf8'))
ECONOMY = CONFIG['records']
MATERIALS = {r['ID']: r for r in ECONOMY['MaterialData']}
GOODS = {r['ID']: r for r in ECONOMY['ShopGoodsData'] if 1 <= r['ID'] <= 24}
ENTRANCES = {r['GachaTypeID']: r for r in ECONOMY['GachaEntranceManage']}
TICKET = next(r for r in ECONOMY['ShopGoodsData'] if r['ID'] == 35311)
SHELF_TWO = tuple(next(r for r in ECONOMY['ShopGoodsData'] if r['ID'] == i) for i in (35311,35312))
# Explicit offline assortment; IDs and quantity caps are validated against MaterialData.
POOL = CONFIG['local_pool']
if len(GOODS) != 24 or TICKET['ItemID'] != 1101 or TICKET['ItemNum'] != 1 or any(x['id'] not in MATERIALS for x in POOL if x['kind']=='material'):
    raise ValueError('economy table evidence mismatch')
if any(r['ItemID'] not in MATERIALS or r['ItemNum'] <= 0 for r in GOODS.values()):
    raise ValueError('shop material evidence mismatch')


def deleted_materials(save, body, c, catalog):
    c.decode(body)
    return 601, c.field(1, 0), 0


def discounts(save, body, c, catalog):
    c.decode(body)
    return 852, c.field(1, 0), 0


def _display(state, c, is_all, requested_type):
    return display(state, c, is_all, requested_type, supply_rotation.pools(state))


def gacha(save, body, c, catalog):
    request = c.decode(body)
    is_all = request.get(1, [0])[0]
    requested_type = request.get(2, [0])[0]
    if is_all not in (0, 1) or requested_type not in (0, 1, 2, 3, 5, 7, 10, 12, 100):
        return 63, c.field(1, 1), 1
    with save.lock:
        state = save.reload()
        if state['main']['level'] < ENTRANCES[2]['UnlockLevel']:
            return 63, c.field(1, 1), 1
        if not state.get('gacha_random'):
            state['gacha_random'] = secrets.randbelow(0x7fffffff) + 1
            save.commit()
        return 63, _display(state, c, is_all, requested_type), 0


def _inventory(state):
    return {r['id']: r for r in state.setdefault('materials', [])}


def _grant(state, item, count):
    rows = _inventory(state)
    if item not in rows:
        rows[item] = {'id': item, 'num': 0}
        state['materials'].append(rows[item])
    rows[item]['num'] += count


def _scalars_valid(req, required, allowed):
    return (set(req) <= set(allowed) and all(tag in req for tag in required)
            and all(len(values) == 1 and isinstance(values[0], int) for values in req.values()))


# CN 2.9 rows include two distinct duplicate-conversion classes.
_avatar_rows = json.loads((Path(__file__).resolve().parents[1] / 'fixtures' / 'gacha_avatars.json').read_text(encoding='utf8'))['avatars']
AVATARS = {row['card']: row for row in _avatar_rows}
FRAGMENTS = {row['fragment']: row for row in _avatar_rows}


def draw(save, body, c, catalog):
    req = c.decode(body)
    if not _scalars_valid(req, (1, 2), range(1, 8)):
        return 59, c.field(1, 1), 1
    kind, num = req[1][0], req[2][0]
    use_hcoin, nonce = req.get(3, [0])[0], req.get(4, [0])[0]
    def fail(): return 59, c.field(1, 1) + c.field(4, nonce), 1
    if kind not in (1, 2, 3, 5, 7, 10, 12) or num not in (1, 10) or use_hcoin not in (0, 1): return fail()
    with save.lock:
        state = deepcopy(save.reload())
        config = supply_rotation.pools(state)[str(kind)]
        if state['main']['level'] < config.get('unlock_level', 9): return fail()
        if not nonce or nonce != state.get('gacha_random'): return fail()
        inventory = _inventory(state)
        if kind == 1:
            if use_hcoin or state['main'].get('friends_point', 0) < config['cost'] * num: return fail()
            state['main']['friends_point'] -= config['cost'] * num
        elif use_hcoin:
            if state['main'].get('hcoin', 0) < config['cost'] * num: return fail()
            state['main']['hcoin'] -= config['cost'] * num
        else:
            ticket = inventory.get(config['ticket'])
            if not ticket or ticket['num'] < num: return fail()
            ticket['num'] -= num
        counters = state.setdefault('gacha_ten_pity', {})
        up_counters = state.setdefault('gacha_pity', {})
        ten = counters.get(str(kind), up_counters.get(str(kind),0) if kind in (3,12) else 0)
        up = up_counters.get(str(kind), 0)
        results = []
        def grant(item):
            split = 0
            if item['kind'] == 'material':
                row = _inventory(state).get(item['id'])
                if (row or {}).get('num', 0) + 1 > MATERIALS[item['id']]['quantityLimit']: raise ValueError('material limit')
                _grant(state, item['id'], 1)
            elif item['kind'] == 'avatar_fragment':
                meta = FRAGMENTS[item['id']]
                existing = next((x for x in state['avatars'] if x['id'] == meta['avatar']), None)
                if existing is None:
                    existing = {'id': meta['avatar'], 'star': 0, 'fragment': 0}
                    state['avatars'].append(existing)
                if existing.get('fragment', 0) + 1 > 9999: raise ValueError('fragment limit')
                existing['fragment'] = existing.get('fragment', 0) + 1
            elif item['kind'] == 'avatar_card':
                meta = AVATARS[item['id']]
                existing = next((x for x in state['avatars'] if x['id'] == meta['avatar']), None)
                if existing and existing.get('star', 0):
                    split = meta['recount'].get(str(existing['star']), 0)
                    if not split or existing.get('fragment', 0) + split > 9999: raise ValueError('fragment limit')
                    existing['fragment'] = existing.get('fragment', 0) + split
                else:
                    if len(state['weapons']) + len(state['stigmata']) >= equipment_limit(state): raise ValueError('equipment limit')
                    uid = max((r['unique_id'] for k in ('weapons','stigmata') for r in state[k]), default=0) + 1
                    if uid > 0xffffffff: raise ValueError('uid overflow')
                    state['weapons'].append({'id':meta['weapon'],'unique_id':uid,'level':1,'exp':0})
                    if existing is None:
                        existing = {'id':meta['avatar'],'fragment':0}
                        state['avatars'].append(existing)
                    existing.update(star=meta['star'],level=1,exp=0,weapon_unique_id=uid,stigmata_unique_id_1=0,stigmata_unique_id_2=0,stigmata_unique_id_3=0)
            else:
                if len(state['weapons']) + len(state['stigmata']) >= equipment_limit(state): raise ValueError('equipment limit')
                uid = max((r['unique_id'] for k in ('weapons','stigmata') for r in state[k]), default=0) + 1
                if uid > 0xffffffff: raise ValueError('uid overflow')
                state['stigmata' if item['kind'] == 'stigmata' else 'weapons'].append({'id':item['id'],'unique_id':uid,'level':1,'exp':0})
            from modules29.story_missions import record_acquisition
            if split:
                record_acquisition(state, meta['fragment'], split)
            elif item['kind'] in ('material', 'avatar_fragment'):
                record_acquisition(state, item['id'], 1)
            return split
        try:
            for _ in range(num):
                ten += 1
                if kind in (5, 7): up += 1
                selected = supply_rotation.choose(state,kind,config,ten,up,secrets.choice)
                if selected['rare']: ten = 0
                up = supply_rotation.progress(state,kind,config,selected['id'],up)
                split = grant(selected)
                bonus = config.get('bonus')
                if bonus: grant(bonus)
                results.append((selected, split, bonus))
        except ValueError:
            return fail()
        supply_rotation.record(state,str(kind),config,results,int(time.time()))
        counters[str(kind)] = ten
        if kind in (5, 7): up_counters[str(kind)] = up
        if kind in (3, 12): up_counters[str(kind)] = ten
        state.setdefault('gacha_counts', {})[str(kind)] = state.setdefault('gacha_counts', {}).get(str(kind), 0) + num
        next_nonce = secrets.randbelow(0x7fffffff) + 1
        while next_nonce == nonce: next_nonce = secrets.randbelow(0x7fffffff) + 1
        state['gacha_random'] = next_nonce
        from modules29 import daily
        daily.record_action(state, 58, num)
        save.data = state
        save.commit()
        result = c.field(1, 0)
        for item, split, bonus in results:
            entry = c.field(1,item['id']) + c.field(2,1) + c.field(3,1)
            if split:
                entry += c.field(4,split)
            # JP interprets is_rare_drop as an invitation to show the review
            # flow. Offline draws have no review service; rarity and pity use
            # the catalog and remain independent of this optional flag.
            if bonus:
                entry += c.field(6,bonus['id']) + c.field(7,1) + c.field(8,1)
            result += c.field(2,entry)
        result += c.field(4,next_nonce) + c.field(5,_display(state,c,1,100))
        return 59, result, 0


def shop(save, body, c, catalog):
    from modules29 import shop29
    return shop29.shop_list(save, body, c, catalog)


def refresh(save, body, c, catalog):
    from modules29 import shop29
    return shop29.refresh_shop(save, body, c, catalog)


def buy(save, body, c, catalog):
    from modules29 import shop29
    return shop29.buy_goods(save, body, c, catalog)
