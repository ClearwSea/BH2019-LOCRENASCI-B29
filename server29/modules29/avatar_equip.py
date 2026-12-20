"""Equipment assignment for catalog-verified local inventory."""

from math import ceil
import json
import time
from functools import lru_cache
from pathlib import Path

from modules29 import daily

_GAL_TRIGGER_COOLDOWN_SEC = 25
# TouchLevelData thresholds (touchExp: Lv1<900, Lv2<2730, Lv3<6720, Lv4<16800, Lv5>=16800)
_GOODFEEL_LEVEL_GAINS = (
    (900, 100),
    (2730, 150),
    (6720, 200),
    (16800, 250),
)
_GOODFEEL_MAX_LEVEL_GAIN = 300

SLOTS = {1: "weapon_unique_id", 2: "stigmata_unique_id_1",
         3: "stigmata_unique_id_2", 4: "stigmata_unique_id_3"}


def dress(save, body, codec, catalog):
    try:
        avatar_id, slot, equipment_id = _scalar(codec, body, (1, 2, 3))
    except ValueError:
        return 40, codec.field(1, 5), 5
    with save.lock:
        state = save.reload()
        avatar = next((row for row in state["avatars"] if row["id"] == avatar_id), None)
        rc = validate_slot(state, avatar, slot, equipment_id, catalog["records"])
        if rc == 0:
            avatar[SLOTS[slot]] = equipment_id
            save.commit()
    return 40, codec.field(1, rc), rc


@lru_cache(maxsize=1)
def _gear_forms():
    """P1 covers starter gear only. Include the validated 2.9 evolution forms."""
    root = Path(__file__).resolve().parent.parent / "fixtures"
    editor = json.loads((root / "editor_catalog29.json").read_text(encoding="utf8"))
    growth = json.loads((root / "growth_catalog.json").read_text(encoding="utf8"))["records"]
    forms = []
    for name, key in (("WeaponData", "weapon_costs"), ("StigmataData", "stigmata_costs")):
        rows = {r["ID"]: r for r in growth[name]}
        forms.append({r["ID"]: r for r in editor[key]
                      if r["ID"] in rows and r["cost"] >= 0
                      and all(rows[r["ID"]][k] == r[k] for k in ("baseType", "maxLv"))})
    return tuple(forms)


@lru_cache(maxsize=1)
def _slot_records():
    fixture = Path(__file__).resolve().parents[1] / 'fixtures' / 'p1_catalog.json'
    return json.loads(fixture.read_text(encoding='utf8'))['records']


def validate_slot(state, avatar, slot, equipment_id, records):
    if avatar is None or int(avatar.get("star", 0)) <= 0:
        return 2
    if slot not in SLOTS or (slot == 1 and equipment_id == 0):
        return 5
    inventory = (
        {item["unique_id"]: item for item in state["weapons"]},
        {item["unique_id"]: item for item in state["stigmata"]},
    )
    if equipment_id and equipment_id not in inventory[slot != 1]:
        return 3
    if equipment_id and any(
        row.get(name, 0) == equipment_id and (row is not avatar or index != slot)
        for row in state["avatars"] for index, name in SLOTS.items()
    ):
        return 4

    avatar_config = next((row for row in records["AvatarData"] if row["avatarID"] == avatar["id"]), None)
    if avatar_config is None:
        return 5
    tables = ({item["ID"]: item for item in records["WeaponData"]},
              {item["ID"]: item for item in records["StigmataData"]})
    total_cost = 0
    for index, name in SLOTS.items():
        uid = equipment_id if index == slot else avatar.get(name, 0)
        if not uid:
            continue
        item = inventory[index != 1].get(uid)
        config = tables[index != 1].get(item["id"]) if item else None
        if config is None and item:
            config = _gear_forms()[index != 1].get(item["id"])
        allowed = avatar_config["weaponBaseTypeList"] if index == 1 else [index - 1]
        if (config is None or config["baseType"] not in allowed
                or not 1 <= item["level"] <= config["maxLv"]):
            return 5
        total_cost += config["cost"]
    cap = next((row["cost"] for row in records["AvatarLevelData"] if row["level"] == avatar["level"]), None)
    if cap is None:
        return 5
    return 6 if total_cost > cap else 0

# Growth uses the actual CN 2.9 table rows; JP parity is not established.
def _row(catalog, table, key, value):
    return next((r for r in catalog['growth']['records'][table] if r[key] == value), None)


def _scalar(c, body, tags):
    data = c.decode(body)
    if any(len(data.get(t, [])) != 1 or not isinstance(data[t][0], int) for t in tags):
        raise ValueError('invalid growth request')
    return [data[t][0] for t in tags]


def _mutate(save, response, c, fn):
    from copy import deepcopy
    with save.lock:
        previous = save.reload()
        state = deepcopy(previous)
        try:
            extra = fn(state)
        except (ValueError, StopIteration):
            return response, c.field(1, 1), 1
        if state != previous:
            save.data = state
            try:
                save.commit()
            except Exception:
                save.data = previous
                raise
    return response, c.field(1, 0) + (extra or b''), 0


def grow_avatar(save, body, c, catalog):
    def update(state):
        aid, mid, count = _scalar(c, body, (1, 2, 3))
        avatar = next(a for a in state['avatars'] if a['id'] == aid and a['star'])
        material = next(m for m in state['materials'] if m['id'] == mid)
        meta = _row(catalog, 'MaterialData', 'ID', mid)
        ameta = _row(catalog, 'AvatarData', 'avatarID', aid)
        player = _row(catalog, 'PlayerLevelData', 'level', state['main']['level'])
        if not count or material['num'] < count or not meta or meta['characterExpProvide'] <= 0:
            raise ValueError('invalid material')
        levels = {r['level']: r for r in catalog['growth']['records']['AvatarLevelData']}
        cap = player['avatarLevelLimit']; level = avatar['level']; exp = avatar.get('exp', 0)
        if level > cap or level == cap and exp >= levels[level]['exp']:
            raise ValueError('avatar capped')
        bonus = _row(catalog, 'MaterialAvatarExpBonusData', 'materialId', mid)
        field = {1:'biologyExpBonus',2:'psychoExpBonus',3:'mechanicExpBonus'}.get(ameta['attribute'])
        room = sum(levels[i]['exp'] for i in range(level, cap + 1)) - exp
        unit = meta['characterExpProvide'] * (bonus[field] if bonus and field else 100)
        if unit <= 0 or room <= 0: raise ValueError('zero gain')
        count = min(count, ceil(room * 100 / unit))
        gain = int(unit * count / 100)
        if gain <= 0: raise ValueError('zero gain')
        exp += gain
        while level < cap and exp >= levels[level]['exp']:
            exp -= levels[level]['exp']; level += 1
        # The daily condition counts successful EXP operations, including partial levels.
        daily.record_action(state, 35)
        avatar.update(level=level, exp=min(exp, levels[level]['exp']) if level == cap else exp)
        material['num'] -= count
    return _mutate(save, 36, c, update)


def star_up(save, body, c, catalog):
    def update(state):
        aid, = _scalar(c, body, (1,))
        avatar = next(a for a in state['avatars'] if a['id'] == aid)
        meta = _row(catalog, 'AvatarData', 'avatarID', aid)
        rows = {r['star']:r for r in catalog['growth']['records']['AvatarStarData'] if r['avatarID'] == aid}
        rank = avatar['star']
        if rank:
            if rank + 1 not in rows: raise ValueError('max rank')
            need = rows[rank]['upgradeFragment']; target = rank + 1
        else:
            target = meta['unlockStar']
            base = meta['baseAvatarID']
            if base and not any(a['id'] == base and a['star'] for a in state['avatars']): raise ValueError('base avatar')
            need = sum(rows[i]['upgradeFragment'] for i in range(target))
            if target not in rows or not _row(catalog, 'WeaponData', 'ID', meta['initialWeapon']): raise ValueError('invalid unlock')
        if need <= 0 or avatar.get('fragment', 0) < need: raise ValueError('fragments')
        from modules29.story_missions import FRAGMENTS, record_acquisition
        # Spending legacy stock proves ownership even without a grant receipt.
        for fragment, info in FRAGMENTS.items():
            if info['avatar'] == aid:
                record_acquisition(state, fragment, need)
                break
        avatar['fragment'] -= need
        if rank:
            avatar['star'] = target
        else:
            from modules29.onboarding import recruit
            recruit(state, dict(avatar=aid, star=target, weapon=meta['initialWeapon']))
    return _mutate(save, 30, c, update)


def _equipment_args(body, c):
    outer = c.decode(body)
    if any(len(outer.get(tag, [])) != 1 or not isinstance(outer[tag][0], bytes) for tag in (1, 2)):
        raise ValueError('equipment request')
    kind, uid = _scalar(c, outer[1][0], (1, 2))
    rows = c.decode(outer[2][0]).get(1, [])
    if not 0 < uid <= 0xffffffff or not rows:
        raise ValueError('equipment request')
    costs = {}
    weapons = {}
    for raw in rows:
        if not isinstance(raw, bytes):
            raise ValueError('ingredient')
        ingredient_type, ident = _scalar(c, raw, (1, 2))
        amount = 1 if ingredient_type == 3 and 3 not in c.decode(raw) else _scalar(c, raw, (3,))[0]
        if ingredient_type == 3:
            if amount != 1 or ident in weapons or ident == uid:
                raise ValueError('weapon ingredient')
            weapons[ident] = raw
            continue
        if ingredient_type != 1 or not 0 < ident <= 0xffffffff or not 0 < amount <= 0xffffffff:
            raise ValueError('ingredient')
        costs[ident] = costs.get(ident, 0) + amount
    return kind, uid, costs, weapons


def _check_training(state, kind, uid):
    work = state.get("dormitory", {}).get("facility_work", {}).get(str(kind))
    if work and work.get("id") == uid:
        raise ValueError("equipment in training")


def equipped_ids(state):
    from modules29.extra_story import bound_equipment_ids
    return bound_equipment_ids(state).union(
        a.get(slot, 0) for a in state["avatars"] for slot in SLOTS.values())


def removal_error(state, kind, item, equipped):
    """Use the forge reason codes for all operations that consume an instance."""
    from modules29.home_full import GRANDKEY_CATALOG
    uid = item["unique_id"]
    if uid in equipped:
        return 5
    if item.get("is_protected") or item.get("wait_select_rune_list"):
        return 7
    if kind == 3 and str(item["id"]) in GRANDKEY_CATALOG["weapon_to_main"]:
        return 11
    try:
        _check_training(state, kind, uid)
    except ValueError:
        return 12
    return 0


def _check_saved_slots(state, uid, records):
    # Evolution keeps the UID. Check the cost and type of the new form even
    # when the wearer is temporarily using a different loadout.
    from modules29.extra_story import saved_loadouts
    for aid, slots in saved_loadouts(state):
        if not isinstance(slots, list) or uid not in slots:
            continue
        if len(slots) != len(SLOTS):
            raise ValueError("invalid saved loadout")
        wearer = next(a.copy() for a in state["avatars"] if str(a["id"]) == str(aid))
        wearer.update(zip(SLOTS.values(), slots))
        if validate_slot(dict(state, avatars=[wearer]), wearer, slots.index(uid) + 1, uid, records):
            raise ValueError("evolved equipment exceeds saved loadout requirements")


def _grow_equipment(save, body, c, catalog, evolve):
    response = 38 if evolve else 32
    def update(state):
        kind, uid, costs, weapons = _equipment_args(body, c)
        if weapons and (not evolve or kind != 3):
            raise ValueError('unexpected weapon')
        if kind not in (3,4): raise ValueError('equipment kind')
        key, table = ('weapons','WeaponData') if kind == 3 else ('stigmata','StigmataData')
        _check_training(state, kind, uid)
        item = next(i for i in state[key] if i['unique_id'] == uid)
        meta = _row(catalog, table, 'ID', item['id'])
        if meta is None or not 1 <= item['level'] <= meta['maxLv']:
            raise ValueError('equipment metadata')
        levels = {r['level']:r for r in catalog['growth']['records']['EquipmentLevelData']}
        stacks = {m['id']:m for m in state['materials']}
        if any(mid not in stacks or stacks[mid]['num'] < n or not _row(catalog,'MaterialData','ID',mid) for mid,n in costs.items()): raise ValueError('materials')
        level = item['level']; exp = item.get('exp',0)
        if evolve:
            if not meta['evoID']:
                raise ValueError('already fully evolved')
            replacement = _row(catalog, table, 'ID', meta['evoID'])
            required = {}
            for spec in meta['evoMaterial']:
                a,b = map(int,spec.split(':'))
                if a and b: required[a] = required.get(a,0)+b
            supplied = costs.copy()
            if weapons:
                from modules29 import forge
                raw = b''.join(c.field(1, entry) for entry in weapons.values())
                try:
                    consumed = forge.ingredients(state, raw, c)
                except forge.Reject as exc:
                    raise ValueError('invalid weapon') from exc
                for (wid, _), amount in consumed.items():
                    supplied[wid] = supplied.get(wid, 0) + amount
            if not replacement or level != meta['maxLv'] or replacement['baseType'] != meta['baseType'] or not required or required != supplied: raise ValueError('evolution')
            if kind == 4 and replacement['setID'] != meta['setID']: raise ValueError('set')
            coin = levels[level]['weaponEvoCost' if kind == 3 else 'stigmataEvoCost']
            # Validate the proposed form in the copied transaction before charging.
            item.update(id=replacement['ID'], level=1, exp=0)
            records = catalog.get('records') or _slot_records()
            _check_saved_slots(state, uid, records)
            for avatar in state['avatars']:
                for slot, field in SLOTS.items():
                    if avatar.get(field, 0) == uid and validate_slot(state, avatar, slot, uid, records):
                        raise ValueError('evolved equipment exceeds slot requirements')
        else:
            gain = 0
            room = sum(levels[i]['Type1'][meta['expType']] for i in range(level, meta['maxLv'])) - exp
            for mid,n in costs.items():
                mat = _row(catalog,'MaterialData','ID',mid); bonus = _row(catalog,'MaterialExpBonusData','materialId',mid)
                if mat['gearExpProvideBase'] <= 0:
                    raise ValueError('ingredient grants no equipment EXP')
                field = 'weaponExpBonus' if kind == 3 else 'stigmataExpBonus'
                unit = mat['gearExpProvideBase'] * (bonus[field] if bonus else 100)
                if unit <= 0: raise ValueError('zero gain')
                costs[mid] = min(n, ceil(max(0, room - gain) * 100 / unit))
                gain += int(unit * costs[mid] / 100)
            if gain <= 0 or level >= meta['maxLv']: raise ValueError('no gain')
            coin = gain # inherited local compatibility policy, not proven 2.9 retail
        if state['main']['scoin'] < coin: raise ValueError('coins')
        for mid,n in costs.items(): stacks[mid]['num'] -= n
        state['main']['scoin'] -= coin
        if not evolve:
            daily.record_action(state, 31)
            daily.record_way(state, 49 if kind == 3 else 50)
            exp += gain; typ = meta['expType']
            while level < meta['maxLv'] and exp >= levels[level]['Type1'][typ]:
                exp -= levels[level]['Type1'][typ]; level += 1
            item.update(level=level,exp=min(exp,levels[level]['Type1'][typ]) if level == meta['maxLv'] else exp)
        descriptor = c.field(1,kind) + c.field(2,uid)
        return c.field(2,descriptor) + (b'' if evolve else c.field(3,100))
    return _mutate(save,response,c,update)


def equipment_power_up(save, body, c, catalog):
    return _grow_equipment(save,body,c,catalog,False)


def equipment_evo(save, body, c, catalog):
    return _grow_equipment(save,body,c,catalog,True)


def disjoin_equipment(save, body, c, catalog):
    def update(state):
        from modules29.p9_growth import affix_recycle_materials

        fields = c.decode(body)
        kind, = _scalar(c, body, (1,))
        ids = c.numeric_list(fields, 2)
        if (kind not in (3, 4, 34) or fields.get(3, [1]) != [1] or not ids or len(ids) > 100
                or len(ids) != len(set(ids)) or any(not 0 < uid <= 0xffffffff for uid in ids)):
            raise ValueError('batch')
        if kind == 34:
            from modules29 import mecha
            material = _row(catalog, 'MaterialData', 'ID', 5400)
            if not material:
                raise ValueError('missing material')
            mecha.disjoin(state, ids, material['quantityLimit'])
            return b''.join(c.field(2, uid) for uid in ids)
        key,table = ('weapons','WeaponData') if kind == 3 else ('stigmata','StigmataData')
        items = {x['unique_id']:x for x in state[key]}
        equipped = equipped_ids(state)
        outputs = {}; price = 0
        for uid in ids:
            item = items.get(uid)
            if item is None: raise ValueError('unknown equipment')
            if removal_error(state, kind, item, equipped): raise ValueError('protected')
            meta = _row(catalog, table, 'ID', item['id'])
            if meta is None or meta['disjoinScoinCost'] < 0:
                raise ValueError('missing recycle recipe')
            materials = [(row['ID'], row['Num']) for row in meta['disjoinAddMaterial'] if row['ID'] and row['Num']]
            if not materials:
                raise ValueError('missing recycle outputs')
            if kind == 4:
                legacy = state.get('stigmata_affixes', {}).get(str(uid), {})
                materials.extend(affix_recycle_materials(item, legacy))
            price += meta['disjoinScoinCost']
            for mid, amount in materials:
                outputs[mid] = outputs.get(mid, 0) + amount
        if state['main']['scoin'] < price: raise ValueError('coins')
        stacks = {m['id']:m for m in state['materials']}
        for mid,n in outputs.items():
            meta = _row(catalog,'MaterialData','ID',mid)
            if not meta or stacks.get(mid,{}).get('num',0)+n > meta['quantityLimit']: raise ValueError('limit')
            if mid not in stacks:
                stacks[mid] = {'id':mid,'num':0}; state['materials'].append(stacks[mid])
            stacks[mid]['num'] += n
        state['main']['scoin'] -= price
        state[key] = [x for x in state[key] if x['unique_id'] not in ids]
        if kind == 4:
            for uid in ids:
                state.get('stigmata_affixes', {}).pop(str(uid), None)
        return b''.join(c.field(2,uid) for uid in ids)
    return _mutate(save,180,c,update)


def set_dress(save, body, c, catalog):
    aid,dress_id = _scalar(c,body,(1,2))
    def update(state):
        avatar = next(a for a in state['avatars'] if a['id'] == aid and a['star'])
        if dress_id not in (0,aid):
            meta = _row(catalog,'DressData','dressID',dress_id)
            if not meta or meta['dressType'] != 1 or aid not in meta['avatarIDList'] or dress_id not in avatar.get('dress_list',[]): raise ValueError('dress')
        avatar['dress_id'] = 0 if dress_id in (0,aid) else dress_id
    return _mutate(save,249,c,update)



def protect_equipment(save, body, c, catalog):
    fields = c.decode(body)
    status = fields.get(1,[])
    if len(status) != 1 or status[0] not in (0,1): raise ValueError('protection status')
    weapon = c.numeric_list(fields,2); stigmata = c.numeric_list(fields,3)
    def update(state):
        if not weapon and not stigmata: raise ValueError('empty protection list')
        for key,ids in (('weapons',weapon),('stigmata',stigmata)):
            inventory = {i['unique_id']:i for i in state[key]}
            if len(ids) != len(set(ids)) or any(uid not in inventory for uid in ids): raise ValueError('equipment ownership')
            for uid in ids: inventory[uid]['is_protected'] = bool(status[0])
    return _mutate(save,75,c,update)


def skill_up(save, body, c, catalog):
    def update(state):
        from modules29 import awake
        fields = c.decode(body)
        aid, skill_id, sub_id = _scalar(c,body,(1,2,3))
        if fields.get(4, [0]) not in ([0], [1]):
            raise ValueError('bulk flag')
        bulk = fields.get(4) == [1]
        avatar = next(a for a in state['avatars'] if a['id'] == aid and a['star'])
        meta = _row(catalog,'AvatarData','avatarID',aid)
        sub = _row(catalog,'AvatarSubSkillData','avatarSubSkillId',sub_id)
        from modules29.p9_growth import ROWS
        artifact_sub = ROWS['AvatarSubSkillData'].get(sub_id)
        owns = sub and sub['skillId'] == skill_id
        if artifact_sub and artifact_sub['ArtifactSkillID'] == skill_id and avatar.get('artifact', {}).get('level', 0):
            owns = True
        if not meta or not sub or skill_id not in meta['skillList'] or not owns: raise ValueError('skill ownership')
        canonical = sub['skillId'] or skill_id
        skills = avatar.setdefault('skill_list',[])
        skill = next((x for x in skills if x['skill_id']==canonical),None)
        current = next((x for x in skill['sub_skill_list'] if x['sub_skill_id']==sub_id),None) if skill else None
        levels = {r['level']:r for r in catalog['growth']['records']['AvatarLevelData']}
        mats = {m['id']:m for m in state['materials']}
        gained = 0
        limit = awake.cap(avatar, sub)
        while True:
            level = current['level'] if current else 0
            if artifact_sub and artifact_sub['skillId'] == 0:
                need = next((r['ArtifactLevel'] for r in artifact_sub['UpLevelArtifactNeedList'] if r['SubSkillLevel'] == level + 1), None)
                if need is None or avatar.get('artifact', {}).get('level', 0) < need:
                    if gained: break
                    raise ValueError('artifact skill requirement')
            required = sub['unlockLv'] + sub['unlockLvAdd'] * level
            if level >= limit:
                if gained: break
                raise ValueError('skill level or star requirement')
            if level == 0:
                coin,points,parts = sub['unlockScoin'],sub['unlockPoint'],sub['unlockItemList']
            else:
                step = sub['scoinLvAdd']
                low,high = (required,required+step-1) if sub['scoinCalc']==0 else (required+1-step,required)
                coin = sum(levels[i]['subSkillScoin'] for i in range(low,high+1) if i in levels)
                points = sub['preLvPoint']
                match = next((r for r in catalog['growth']['records']['AvatarSubSkillLevelDataV2'] if r['ItemType']==sub['itemType'] and r['SkillLevel']==level+1),None)
                if sub['itemType'] and not match:
                    raise ValueError('missing skill cost')
                parts = match['ItemList'] if match else []
            # Tips_Dorm_AvatarSP: exhaust this avatar's training SP first.
            trained = min(points, max(0, avatar.get('dorm_skill_point', 0)))
            if state['main'].get('scoin',0) < coin or state['main'].get('skill_point',0) < points - trained:
                if gained: break
                raise ValueError('skill cost')
            costs = {}
            for row in parts:
                if row['itemMetaID'] and row['itemNum']: costs[row['itemMetaID']] = costs.get(row['itemMetaID'],0)+row['itemNum']
            if any(mid not in mats or mats[mid]['num'] < n for mid,n in costs.items()):
                if gained: break
                raise ValueError('skill materials')
            for mid,n in costs.items(): mats[mid]['num'] -= n
            if trained:
                avatar['dorm_skill_point'] -= trained
            state['main']['scoin'] -= coin
            state['main']['skill_point'] = state['main'].get('skill_point', 0) - (points - trained)
            if skill is None:
                skill={'skill_id':canonical,'sub_skill_list':[]}; skills.append(skill)
            if current is None:
                current={'sub_skill_id':sub_id,'level':1,'is_mask':False}
                skill['sub_skill_list'].append(current)
            else:
                current['level'] += 1
            gained += 1
            if not bulk: break
        from modules29 import story_missions
        daily.record_action(state, 50, gained)
        if gained:
            story_missions.record_event(state, 25, aid, gained)
            story_missions.record_event(state, 37, amount=gained)
    return _mutate(save,51,c,update)


def sell_equipment(save, body, c, catalog):
    import struct
    def update(state):
        fields = c.decode(body)
        if len(fields.get(1, [])) != 1 or not isinstance(fields[1][0], bytes):
            raise ValueError('sale list')
        rows = c.decode(fields[1][0]).get(1, [])
        if not rows or len(rows)>100: raise ValueError('sale batch')
        selected=[]; seen=set(); price=0
        equipped = equipped_ids(state)
        inventories={3:{i['unique_id']:i for i in state['weapons']},4:{i['unique_id']:i for i in state['stigmata']}}
        f32=lambda x: struct.unpack('<f',struct.pack('<f',x))[0]
        for raw in rows:
            if not isinstance(raw, bytes): raise ValueError('sale item')
            desc=c.decode(raw)
            if len(desc.get(1,[]))!=1 or len(desc.get(2,[]))!=1: raise ValueError('sale item')
            kind,uid=desc[1][0],desc[2][0]
            if (kind not in (3, 4) or not isinstance(uid, int) or not 0 < uid <= 0xffffffff
                    or uid in seen or desc.get(3, [1]) not in ([0], [1])):
                raise ValueError('sale item')
            seen.add(uid); item=inventories[kind].get(uid)
            if not item or removal_error(state, kind, item, equipped): raise ValueError('protected or equipped')
            table='WeaponData' if kind==3 else 'StigmataData'; meta=_row(catalog,table,'ID',item['id'])
            if meta is None: raise ValueError('missing equipment sale metadata')
            level=item['level']
            if not 1 <= level <= meta['maxLv']: raise ValueError('equipment level')
            value=f32(f32(meta['sellPriceBase'])+f32(f32(meta['sellPriceAdd'])*f32(level-1)))
            if value < 0 or value != int(value): raise ValueError('non-integral sale price unsupported')
            price += int(value); selected.append((kind,uid))
        main = state['main']
        if main['scoin']+price > main.get('scoin_limit', 100_000_000): raise ValueError('coin limit')
        state['main']['scoin'] += price
        for kind,key in ((3,'weapons'),(4,'stigmata')):
            sold={uid for typ,uid in selected if typ==kind}
            state[key]=[i for i in state[key] if i['unique_id'] not in sold]
            if kind == 4:
                for uid in sold:
                    state.get('stigmata_affixes', {}).pop(str(uid), None)
        return c.field(2,price)
    return _mutate(save,34,c,update)


def add_goodfeel(save, body, c, catalog):
    """Apply bridge GalTouch goodfeel gain (154 -> 155)."""
    fields = c.decode(body)
    aid = fields.get(1, [0])[0]
    raw_amount = fields.get(2, [0])[0]
    if not isinstance(aid, int) or not isinstance(raw_amount, int):
        raise ValueError('invalid AddGoodfeelReq')
    amount = raw_amount & 0xffffffff
    if amount & 0x80000000:
        amount -= 1 << 32
    def update(state):
        avatar = next((a for a in state['avatars'] if a['id'] == aid and a.get('star', 0)), None)
        if not aid or avatar is None or amount < 0:
            raise ValueError('goodfeel target or amount')
        daily.roll_goodfeel(state)
        avatar['touch_goodfeel'] = min(0xffffffff, avatar.get('touch_goodfeel', 0) + amount)
        avatar['today_has_add_goodfeel'] = min(0xffffffff, avatar.get('today_has_add_goodfeel', 0) + amount)
        avatar.setdefault('stage_goodfeel', 0)
    return _mutate(save, 155, c, update)


def _bubble_goodfeel_gain(avatar):
    total = int(avatar.get('touch_goodfeel', 0)) + int(avatar.get('stage_goodfeel', 0))
    for threshold, gain in _GOODFEEL_LEVEL_GAINS:
        if total < threshold:
            return gain
    return _GOODFEEL_MAX_LEVEL_GAIN


def gal_trigger(save, body, c, catalog):
    """Select a client-provided GalInteract bubble event candidate (913 -> 914)."""
    fields = c.decode(body)
    aid = fields.get(1, [0])[0]
    if fields.get(1) != [aid] or not isinstance(aid, int) or aid > 0xffffffff:
        return 914, c.field(1, 1), 1
    try:
        candidates = c.numeric_list(fields, 2)
    except ValueError:
        return 914, c.field(1, 1), 1
    if any(v > 0xffffffff for v in candidates):
        return 914, c.field(1, 1), 1
    matched = [v for v in candidates if v and v // 10000 == aid]
    if not matched:
        matched = [v for v in candidates if v]
    def choose(state):
        if not matched or not any(a["id"] == aid and a.get("star") for a in state["avatars"]):
            raise ValueError('invalid event')
        entry = state.setdefault('gal_triggers', {}).setdefault(str(aid), {})
        if time.time() < entry.get('next_at', 0):
            return c.field(2, 0) + c.field(3, aid)
        if entry.get('pending') not in matched:
            idx = entry.get('cursor', 0) % len(matched)
            entry.update(cursor=idx + 1, pending=matched[idx])
        return c.field(2, entry['pending']) + c.field(3, aid)
    return _mutate(save, 914, c, choose)


def take_gal_trigger(save, body, c, catalog):
    """Complete a GalInteract bubble event (915 -> 916) and grant level-scaled goodfeel."""
    fields = c.decode(body)
    aid = fields.get(1, [0])[0]
    event_id = fields.get(2, [0])[0]
    if (not isinstance(aid, int) or not isinstance(event_id, int)
            or fields.get(1) != [aid] or fields.get(2) != [event_id]):
        return 916, c.field(1, 1), 1
    def update(state):
        avatar = next((a for a in state['avatars'] if a['id'] == aid and a.get('star', 0)), None)
        entry = state.get('gal_triggers', {}).get(str(aid), {})
        if (not aid or avatar is None or not event_id or entry.get('pending') != event_id
                or time.time() < entry.get('next_at', 0)):
            raise ValueError('gal trigger avatar')
        daily.roll_goodfeel(state)
        gain = _bubble_goodfeel_gain(avatar)
        avatar['touch_goodfeel'] = min(0xffffffff, avatar.get('touch_goodfeel', 0) + gain)
        avatar['today_has_add_goodfeel'] = min(0xffffffff, avatar.get('today_has_add_goodfeel', 0) + gain)
        avatar.setdefault('stage_goodfeel', 0)
        entry.pop('pending')
        entry['next_at'] = time.time() + _GAL_TRIGGER_COOLDOWN_SEC
        return c.field(2, aid) + c.field(3, event_id)
    return _mutate(save, 916, c, update)
