"""Opt-in local GM operations over the shared persistent Save."""
from modules29.resource_recovery import equipment_limit, sync_capacity
from copy import deepcopy
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
CATALOG = json.loads((BASE / 'fixtures/growth_catalog.json').read_text(encoding='utf8'))['records']
ROWS = {name: {row['avatarID' if name == 'AvatarData' else 'ID']: row for row in CATALOG[name]}
        for name in ('AvatarData', 'WeaponData', 'StigmataData', 'MaterialData')}
P1 = json.loads((BASE / 'fixtures/p1_catalog.json').read_text(encoding='utf8'))['records']
CARDS = {r['card']: r for r in json.loads((BASE / 'fixtures/gacha_avatars.json').read_text(encoding='utf8'))['avatars']}
UINT_MAX = 0xffffffff


def _uint(value, positive=False):
    if type(value) is not int or not int(positive) <= value <= UINT_MAX:
        raise ValueError('invalid integer')
    return value


def snapshot(save):
    with save.lock:
        return deepcopy(save.reload())


def replace_state(save, state):
    if not isinstance(state, dict):
        raise ValueError('invalid state')
    _validate_state(state)
    with save.lock:
        previous = save.reload()
        save.data = deepcopy(state)
        try:
            save.commit()
        except Exception:
            save.data = previous
            raise
        return deepcopy(save.data)


def _validate_state(state):
    inventories = {}
    for key, table in (('weapons', 'WeaponData'), ('stigmata', 'StigmataData')):
        for item in state[key]:
            uid = _uint(item['unique_id'], True)
            meta = ROWS[table].get(item['id'])
            if uid in inventories or not meta or not 1 <= item['level'] <= meta['maxLv']:
                raise ValueError('invalid equipment')
            inventories[uid] = (key, item)
    player = next((r for r in CATALOG['PlayerLevelData'] if r['level'] == state['main']['level']), None)
    if not player: raise ValueError('invalid player level')
    avatars = set()
    equipped = set()
    for avatar in state['avatars']:
        aid = avatar['id']
        if aid in avatars or aid not in ROWS['AvatarData'] or not 1 <= avatar.get('level', 1) <= player['avatarLevelLimit']:
            raise ValueError('invalid avatar')
        avatars.add(aid)
        for field, kind in [('weapon_unique_id', 'weapons')] + [(f'stigmata_unique_id_{n}', 'stigmata') for n in (1,2,3)]:
            uid = avatar.get(field, 0)
            if uid:
                if uid in equipped or uid not in inventories or inventories[uid][0] != kind:
                    raise ValueError('invalid equipped item')
                equipped.add(uid)
    seen = set()
    for material in state['materials']:
        mid = material['id']; meta = ROWS['MaterialData'].get(mid)
        if mid in seen or not meta or not 0 <= _uint(material['num']) <= meta['quantityLimit']:
            raise ValueError('invalid material')
        seen.add(mid)
    for key in ('hcoin','scoin','stamina','friends_point'):
        _uint(state['main'].get(key, 0))


DEFAULT_NICKNAME = '免费版本禁止倒卖'
DEFAULT_SELF_DESC = '开源免费版本，仅供学习与技术交流，禁止倒卖，版权归米哈游所有'


def reset_account(save):
    with save.lock:
        old = save.reload()
        state = json.loads((BASE / 'fixtures/save_v29.json').read_text(encoding='utf8'))
        state['uid'], state['token'] = old['uid'], old['token']
        state['main'].update(
            auto_equipment_limit=state['main']['equipment_size_limit'],
            nickname=DEFAULT_NICKNAME,
            self_desc=DEFAULT_SELF_DESC,
            stamina_recover_config_time=360,
            skill_point_recover_config_time=360,
        )
        sync_capacity(state)
        return replace_state(save, state)


def apply_full_preset(save):
    with save.lock:
        old = save.reload()
        state = json.loads((BASE / 'fixtures/save_v29_lv80.json').read_text(encoding='utf8'))
        from save29 import GUIDE_IDS
        state['finished_guides'] = sorted(GUIDE_IDS)
        state['full_tech_preset'] = True
        state['uid'], state['token'] = old['uid'], old['token']
        state['main'].update(nickname=DEFAULT_NICKNAME, self_desc=DEFAULT_SELF_DESC,
                             hcoin=1000000, scoin=1000000, stamina=160,
                             friends_point=50000, skill_point=50,
                             skill_point_limit=200, equipment_size_limit=2500,
                             stamina_recover_config_time=360,
                             skill_point_recover_config_time=360)
        state['avatars'], state['weapons'], state['stigmata'] = [], [], []
        stigmas = (30001, 30062, 30115)
        configs = {r['ID']: r for r in P1['StigmataData']}
        if any(configs[i]['baseType'] != slot for slot, i in enumerate(stigmas, 1)):
            raise ValueError('starter stigmata mismatch')
        weapons = {r['ID']: r for r in P1['WeaponData']}
        avatars = {r['avatarID']: r for r in P1['AvatarData']}
        cap = next(r['cost'] for r in P1['AvatarLevelData'] if r['level'] == 80)
        uid = 0
        for row in CATALOG['AvatarData']:
            weapon = row['initialWeapon']; meta = weapons.get(weapon)
            if not meta or meta['baseType'] not in avatars[row['avatarID']]['weaponBaseTypeList'] or meta['cost'] + sum(configs[i]['cost'] for i in stigmas) > cap:
                raise ValueError('incompatible starter loadout')
            uid += 1
            state['weapons'].append({'id': weapon, 'unique_id': uid, 'level': 1, 'exp': 0})
            avatar = {'id': row['avatarID'], 'star': row['unlockStar'], 'level': 80,
                      'exp': 0, 'fragment': 0, 'weapon_unique_id': uid}
            for slot, identity in enumerate(stigmas, 1):
                uid += 1
                state['stigmata'].append({'id': identity, 'unique_id': uid, 'level': 1, 'exp': 0})
                avatar[f'stigmata_unique_id_{slot}'] = uid
            state['avatars'].append(avatar)
        starter = (1101, 1102, 1103, 1104, 3000, 4005)
        state['materials'] = [{'id': mid, 'num': min(100, ROWS['MaterialData'][mid]['quantityLimit'] - 1)} for mid in starter]
        return replace_state(save, state)


def grant(save, request):
    """Grant a batch: {items: [{kind: material|weapon|stigmata, id, count}], resources: {...}}."""
    if not isinstance(request, dict) or set(request) - {'items', 'resources', 'levels'}:
        raise ValueError('invalid grant')
    items, resources, levels = request.get('items', []), request.get('resources', {}), request.get('levels', {})
    if not isinstance(items, list) or not isinstance(resources, dict) or not isinstance(levels, dict) or not (items or resources or levels):
        raise ValueError('empty or invalid grant')
    if set(resources) - {'hcoin', 'scoin', 'stamina', 'friends_point'}:
        raise ValueError('unknown resource')
    with save.lock:
        state = deepcopy(save.reload())
        for key, amount in resources.items():
            _uint(amount, True)
            total = state['main'].get(key, 0) + amount
            if key == "scoin" and total > state["main"].get("scoin_limit", 100_000_000): raise ValueError("金币已达到上限或剩余容量不足")
            _uint(total)
            state['main'][key] = total
        if set(levels) - {'player', 'avatars'} or not isinstance(levels.get('avatars', {}), dict):
            raise ValueError('invalid levels')
        if 'player' in levels:
            level = _uint(levels['player'], True)
            if level > 80: raise ValueError('player level')
            state['main'].update(level=level, exp=0)
            if 'auto_equipment_limit' in state['main']:
                sync_capacity(state)
        from modules29 import awake
        changes = levels.get('avatars', {})
        for raw_id, level in changes.items():
            if not isinstance(raw_id, str) or not raw_id.isdecimal(): raise ValueError('avatar id')
            avatar = next((a for a in state['avatars'] if a['id'] == int(raw_id) and a.get('star')), None)
            level = _uint(level, True)
            player = next(r for r in CATALOG['PlayerLevelData'] if r['level'] == state['main']['level'])
            if not avatar or level > player['avatarLevelLimit']: raise ValueError('avatar level')
            avatar.update(level=level, exp=0)
            other = awake.PARTNER.get(avatar['id'])
            if other and str(other) in changes and changes[str(other)] != level:
                raise ValueError('觉醒角色与原角色需要使用相同等级')
            for partner in state['avatars']:
                if partner['id'] == other and partner.get('star'):
                    partner.update(level=level, exp=0)
        from modules29.story_missions import record_acquisition
        for item in items:
            if not isinstance(item, dict) or not {'kind', 'id', 'count'} <= set(item) or set(item) - {'kind', 'id', 'count', 'level'}:
                raise ValueError('invalid item')
            kind, identity, count = item['kind'], _uint(item['id'], True), _uint(item['count'], True)
            if kind == 'avatar_fragment':
                if 'level' in item: raise ValueError('fragment level')
                from modules29.shop_supply import FRAGMENTS
                meta = FRAGMENTS.get(identity)
                if not meta: raise ValueError('unknown fragment')
                avatar = next((a for a in state['avatars'] if a['id'] == meta['avatar']), None)
                if avatar is None:
                    avatar = {'id': meta['avatar'], 'star': 0, 'fragment': 0}
                    state['avatars'].append(avatar)
                total = avatar.get('fragment', 0) + count
                if total > 9999: raise ValueError('fragment limit 商品碎片已达上限或剩余容量不足')
                avatar['fragment'] = total
                record_acquisition(state, identity, count)
                continue
            if kind in ('avatar', 'avatar_card'):
                if count != 1 or 'level' in item: raise ValueError('invalid avatar grant')
                meta = (next((r for r in CARDS.values() if r['avatar'] == identity), None)
                        if kind == 'avatar' else CARDS.get(identity))
                if not meta: raise ValueError('unknown avatar')
                existing = next((a for a in state['avatars'] if a['id'] == meta['avatar']), None)
                if existing and existing.get('star'):
                    if kind == 'avatar': raise ValueError('avatar already owned')
                    split = meta['recount'].get(str(existing['star']), 0)
                    if not split or existing.get('fragment', 0) + split > 9999: raise ValueError('fragment limit 商品碎片已达上限或剩余容量不足')
                    existing['fragment'] = existing.get('fragment', 0) + split
                    record_acquisition(state, meta['fragment'], split)
                else:
                    inventory = state['weapons'] + state['stigmata']
                    if len(inventory) >= equipment_limit(state): raise ValueError('equipment limit 装备容量不足')
                    uid = _uint(max((r['unique_id'] for r in inventory), default=0) + 1, True)
                    state['weapons'].append({'id':meta['weapon'], 'unique_id':uid, 'level':1, 'exp':0})
                    if existing is None:
                        existing = {'id':meta['avatar'], 'fragment':0}; state['avatars'].append(existing)
                    existing.update(star=meta['star'], level=1, exp=0, weapon_unique_id=uid,
                                    stigmata_unique_id_1=0, stigmata_unique_id_2=0, stigmata_unique_id_3=0)
                continue
            table = {'material': 'MaterialData', 'weapon': 'WeaponData', 'stigmata': 'StigmataData'}.get(kind)
            if table is None or identity not in ROWS[table]:
                raise ValueError('unknown item')
            if kind == 'material':
                if 'level' in item: raise ValueError('material level')
                row = next((r for r in state['materials'] if r['id'] == identity), None)
                total = (row['num'] if row else 0) + count
                if total > ROWS[table][identity]['quantityLimit']:
                    raise ValueError('material limit 材料已达上限或剩余容量不足')
                record_acquisition(state, identity, count)
                if row: row['num'] = total
                else: state['materials'].append({'id': identity, 'num': total})
            else:
                level = _uint(item.get('level', 1), True)
                if level > ROWS[table][identity]['maxLv']: raise ValueError('equipment level')
                inventory = state['weapons'] + state['stigmata']
                if len(inventory) + count > equipment_limit(state):
                    raise ValueError('equipment limit 装备容量不足')
                uid = max((r['unique_id'] for r in inventory), default=0)
                _uint(uid + count)
                target = state['weapons' if kind == 'weapon' else 'stigmata']
                target.extend({'id': identity, 'unique_id': uid + i, 'level': level, 'exp': 0} for i in range(1, count + 1))
        return replace_state(save, state)
