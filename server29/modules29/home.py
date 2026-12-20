"""JP 2.9 Island and dormitory endpoints with CN catalog-backed configuration."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import time

from modules29 import resource_recovery
from modules29.missions_mail import grant_earned
from modules29.presets_gm import ROWS, replace_state

DATA = json.loads(
    (Path(__file__).resolve().parents[1] / 'fixtures' / 'home_catalog.json').read_text(encoding='utf8')
)
DORM_CATALOG = json.loads(
    (Path(__file__).resolve().parents[1] / 'fixtures' / 'dorm_catalog.json').read_text(encoding='utf8')
)
HOME_RULES = json.loads(
    (Path(__file__).resolve().parents[1] / 'fixtures' / 'home_rules29.json').read_text(encoding='utf8')
)
CABIN_TECH_NODES = {
    (row['Cabin'], row['X'], row['Y']): row for row in HOME_RULES['tech_nodes']
}
COLLECT_CABIN = '3'
CABIN_CAPS = {
    str(kind): max(row['max_level'] for key, row in HOME_RULES['extend_grades'].items()
                   if key.startswith(f'{kind}:'))
    for kind in DATA['cabin_types']
}
_DEFAULT_SURFACES = ((140015, 0, 0, 0, 0), (140013, 0, 0, 0, 0), (140016, 0, 0, 0, 0))


def seed_dorm_starter(dorm):
    if dorm.get('starter_seeded'):
        return
    depot = dorm.setdefault('depot', {})
    got = set(dorm.get('furniture_id_list', []))
    for fid, count in DORM_CATALOG['starter_depot'].items():
        depot[fid] = max(int(depot.get(fid, 0)), count)
        got.add(int(fid))
    dorm['furniture_id_list'] = sorted(got)
    unlocked = set(dorm.get('has_unlock_furniture_id_list', []))
    unlocked.update(r['id'] for r in DORM_CATALOG['furniture'].values() if r['initial_unlock'] == 1)
    dorm['has_unlock_furniture_id_list'] = sorted(unlocked)
    dorm['starter_seeded'] = True


def _ensure_dorm_starter(save):
    from modules29.home_full import recover_training
    with save.lock:
        state = deepcopy(save.reload())
        now = int(time.time())
        recovered = recover_training(state, now)
        dorm = state.setdefault('dormitory', {})
        if 'power' in dorm:
            power, next_at, _ = dorm_power(dorm, now)
            if power != dorm['power'] or next_at != dorm.get('power_recover_time', 0):
                dorm.update(power=power, power_recover_time=next_at)
                recovered = True
        if state.get('dormitory', {}).get('starter_seeded'):
            return replace_state(save, state) if recovered else state
        seed_dorm_starter(state.setdefault('dormitory', {}))
        return replace_state(save, state)


def pay_cost(state, *, scoin=0, hcoin=0, materials=()):
    costs = Counter()
    for ident, quantity in materials:
        if quantity:
            costs[int(ident)] += int(quantity)
    main = state['main']
    inventory = {item['id']: item for item in state['materials']}
    if (main.get('scoin', 0) < scoin or main.get('hcoin', 0) < hcoin
            or any(inventory.get(ident, {}).get('num', 0) < n for ident, n in costs.items())):
        return False
    if scoin:
        main['scoin'] -= scoin
    if hcoin:
        main['hcoin'] -= hcoin
    for ident, n in costs.items():
        inventory[ident]['num'] -= n
    return True


def cabin_position(tech):
    try:
        return tuple(resource_recovery.signed_coordinate(tech[key]) for key in ('pos_x', 'pos_y'))
    except (KeyError, TypeError, ValueError):
        return None


def cabin_tech_nodes(state, kind):
    island = state.get('island', {})
    level = int(island.get('cabin_levels', {}).get(str(kind), 1))
    nodes = {}
    for tech in island.get('cabin_techs', {}).get(str(kind), ()):
        pos = cabin_position(tech)
        if pos is None:
            continue
        row = CABIN_TECH_NODES.get((int(kind), *pos))
        if row is not None and level >= row['UnlockLevel']:
            nodes[pos] = row
    return nodes


def _houses(state):
    dorm = state.get('dormitory', {})
    houses = dorm.get('houses')
    if isinstance(houses, dict) and houses:
        return houses
    hid = str(DATA['house_id'])
    return {
        hid: {
            'level': int(dorm.get('house_levels', {}).get(hid, 1)),
            'rooms': list(DATA['rooms']),
        }
    }


def _house(state, codec, house_id=None):
    dorm = state.get('dormitory', {})
    houses = _houses(state)
    hid = int(house_id) if house_id is not None else int(DATA['house_id'])
    hmeta = houses.get(str(hid), {'level': 1, 'rooms': list(DATA['rooms'])})
    furniture = dorm.get('room_furniture', {})
    residents = dorm.get('room_avatars', {})
    house_names = dorm.get('house_names', {})
    room_names = dorm.get('room_names', {})
    rooms = []
    for room_id in hmeta.get('rooms', DATA['rooms']):
        room = codec.field(1, room_id)
        rname = room_names.get(str(room_id))
        if isinstance(rname, str) and rname:
            room += codec.field(2, rname)
        rows = furniture[str(room_id)] if str(room_id) in furniture else _DEFAULT_SURFACES
        for row in rows:
            room += codec.field(3, b''.join(codec.field(tag, value) for tag, value in enumerate(row, 1)))
        for avatar in residents.get(str(room_id), []):
            room += codec.field(4, avatar)
        rooms.append(codec.field(3, room))
    level = int(hmeta.get('level', 1))
    out = codec.field(1, hid)
    hname = house_names.get(str(hid))
    if isinstance(hname, str) and hname:
        out += codec.field(2, hname)
    return out + b''.join(rooms) + codec.field(4, level)


def island(save, body, codec, catalog):
    if codec.decode(body):
        return 157, codec.field(1, 1), 1
    # An expired timer is not clickable in the native island view. Settle
    # before projecting 157, including offline time at the previous rate.
    with save.lock:
        state = deepcopy(save.reload())
        now = int(time.time())
        upgrades = state.get('island', {}).get('cabin_upgrades', {})
        changed = False
        for key, deadline in list(upgrades.items()):
            if not 0 < deadline <= now or key not in {str(k) for k in DATA['cabin_types']}:
                continue
            levels = state['island'].setdefault('cabin_levels', {})
            level = levels.get(key, 1) + 1
            if f'{key}:{level}' not in DORM_CATALOG['cabin_levels']:
                continue
            if key == COLLECT_CABIN:
                settle_collect_progress(state, deadline)
            levels[key] = level
            del upgrades[key]
            changed = True
        if changed:
            replace_state(save, state)
    island_state = state.get('island', {})
    levels = island_state.get('cabin_levels', {})
    extends = island_state.get('cabin_extends', {})
    upgrades = island_state.get('cabin_upgrades', {})
    reply = codec.field(1, 0)
    for kind in DATA['cabin_types']:
        key = str(kind)
        cabin = (codec.field(1, kind) + codec.field(2, levels.get(key, 1))
                 + codec.field(3, extends.get(key, 1)) + codec.field(4, upgrades.get(key, 0)))
        for pos_x, pos_y in cabin_tech_nodes(state, kind):
            cabin += codec.field(5, codec.field(1, pos_x) + codec.field(2, pos_y))
        reply += codec.field(2, cabin)
    return 157, reply + codec.field(3, 0), 0


def level_up_cabin(save, body, codec, catalog):
    """Start any Island cabin upgrade backed by 2.9 CabinLevelData."""
    failure = 159, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        if set(req) != {1} or len(req[1]) != 1 or not isinstance(req[1][0], int):
            return failure
        cabin_type = req[1][0]
    except ValueError:
        return failure
    if cabin_type not in DATA['cabin_types']:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        island_state = state.setdefault('island', {})
        key = str(cabin_type)
        upgrades = island_state.setdefault('cabin_upgrades', {})
        if key in upgrades:
            return failure
        cur_lv = int(island_state.get('cabin_levels', {}).get(key, 1))
        next_lv = cur_lv + 1
        lvl_cfg = DORM_CATALOG.get('cabin_levels', {}).get(f'{cabin_type}:{next_lv}')
        # Six training cabins have dormant 21-25 rows but no fifth grade.
        # A terminal level must not ask the client to buy another extension.
        if lvl_cfg is None or next_lv > CABIN_CAPS[key]:
            return failure
        grade = int(island_state.get('cabin_extends', {}).get(key, 1))
        grade_cfg = HOME_RULES['extend_grades'].get(f'{key}:{grade}')
        if not grade_cfg or next_lv > grade_cfg['max_level']:
            return 159, codec.field(1, 6), 6
        if state['main']['level'] < lvl_cfg['player_level']:
            return 159, codec.field(1, 2), 2
        if state['main']['scoin'] < lvl_cfg['scoin']:
            return 159, codec.field(1, 3), 3
        if not pay_cost(state, scoin=lvl_cfg['scoin'], materials=lvl_cfg['materials']):
            return 159, codec.field(1, 4), 4
        duration = max(1, int(lvl_cfg.get('duration', 60)))
        deadline = int(time.time()) + duration
        if deadline > 0xffffffff:
            return failure
        upgrades[key] = deadline
        replace_state(save, state)
    return 159, codec.field(1, 0), 0


POWER_INTERVAL = 1800
POWER_RECOVERY = 2


def dorm_power(dorm, now):
    facility_level = int(dorm.get('facility_levels', {}).get('7', 1))
    cfg = DORM_CATALOG['facilities'].get(f'7:{facility_level}', {})
    limit = int(cfg.get('energy_limit_bonus') or DATA['power_limit'])
    power = min(limit, int(dorm.get('power', limit)))
    if power >= limit:
        return power, 0, limit
    next_at = int(dorm.get('power_recover_time') or now + POWER_INTERVAL)
    if now >= next_at:
        intervals = (now - next_at) // POWER_INTERVAL + 1
        power = min(limit, power + intervals * POWER_RECOVERY)
        next_at = next_at + intervals * POWER_INTERVAL if power < limit else 0
    return power, next_at, limit


def dorm(save, body, codec, catalog):
    try:
        req = codec.decode(body)
    except ValueError:
        return 702, codec.field(1, 1), 1
    types = req.get(1, [0])
    if set(req) - {1} or len(types) != 1 or type(types[0]) is not int:
        return 702, codec.field(1, 1), 1
    kind = types[0]
    if kind not in (0, 1, 2, 3, 4):
        return 702, codec.field(1, 1) + codec.field(2, kind), 1

    state = _ensure_dorm_starter(save)
    events = b''
    if kind in (0,3):
        from modules29 import dorm_events
        state, events = dorm_events.query(save,codec)
    data = state.get('dormitory', {})
    reply = codec.field(1, 0) + codec.field(2, kind) + events
    if kind in (0, 1):
        for hid_str in sorted(_houses(state), key=int):
            reply += codec.field(3, _house(state, codec, int(hid_str)))
        for plot_id in data.get('finish_talk_plot_id_list', []):
            reply += codec.field(4, int(plot_id))
        for identity, count in data.get('depot', {}).items():
            reply += codec.field(5, codec.field(1, int(identity)) + codec.field(2, count))
    if kind in (0, 1, 2):
        facilities = b''
        flevels = data.get('facility_levels', {})
        fwork = data.get('facility_work', {})
        for facility in DATA['facility_types']:
            key = str(facility)
            job = fwork.get(key)
            entry = (codec.field(1, facility) + codec.field(2, flevels.get(key, 1))
                     + codec.field(3, job['id'] if isinstance(job, dict) else 0))
            if isinstance(job, dict) and job.get('begin_time'):
                entry += codec.field(4, int(job['begin_time']))
            facilities += codec.field(1, entry)
        upgrade = data.get('facility_upgrade')
        if upgrade:
            facilities += codec.field(2, upgrade['type']) + codec.field(3, upgrade.get('end_time', 0))
        now = int(time.time())
        power, next_at, limit = dorm_power(data, now)
        store_stamina = int(data.get('store_stamina', 0))
        facilities += (codec.field(4, store_stamina) + codec.field(5, 1)
                       + codec.field(10, power)
                       + codec.field(11, max(0, next_at - now)) + codec.field(12, POWER_INTERVAL)
                       + codec.field(13, limit) + codec.field(14, DATA['power_limit'])
                       + codec.field(16, POWER_RECOVERY) + codec.field(17, POWER_RECOVERY) + codec.field(18, 0))
        reply += codec.field(9, facilities)
    if kind in (0, 1, 4):
        display = data.get('display', {})
        reply += (codec.field(11, display.get('show_house', DATA['house_id']))
                  + codec.field(12, display.get('show_room', DATA['rooms'][0])))
        if display.get('visit_avatar'):
            reply += codec.field(13, display['visit_avatar'])
        if 'is_allow_visit' in display:
            reply += codec.field(14, int(bool(display['is_allow_visit'])))
    if kind in (0, 1, 3):
        last_stamina = int(data.get('last_take_dorm_daily_stamina_time', 0))
        if last_stamina:
            reply += codec.field(15, last_stamina)
    return 702, reply, 0


def house(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        want = codec.numeric_list(req, 1)
    except ValueError:
        return 704, codec.field(1, 1), 1
    if set(req) - {1}:
        return 704, codec.field(1, 1), 1
    state = save.reload()
    owned = _houses(state)
    if any(i != 0 and str(i) not in owned for i in want):
        return 704, codec.field(1, 1), 1
    selected = sorted(owned, key=int) if (not want or 0 in want) else [str(i) for i in want]
    return 704, codec.field(1, 0) + b''.join(codec.field(2, _house(state, codec, int(h))) for h in selected), 0


def depot(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        ids = codec.numeric_list(req, 1)
    except ValueError:
        return 708, codec.field(1, 1), 1
    if set(req) - {1}:
        return 708, codec.field(1, 1), 1
    data = _ensure_dorm_starter(save).get('dormitory', {}).get('depot', {})
    rows = [codec.field(2, codec.field(1, int(i)) + codec.field(2, count))
            for i, count in data.items() if not ids or 0 in ids or int(i) in ids]
    return 708, codec.field(1, 0) + b''.join(rows), 0


def history(save, body, codec, catalog):
    if codec.decode(body):
        return 720, codec.field(1, 1), 1
    data = _ensure_dorm_starter(save).get('dormitory', {})
    furniture = b''.join(codec.field(2, i) for i in data.get('furniture_id_list', []))
    unlocked = b''.join(codec.field(3, i) for i in data.get('has_unlock_furniture_id_list', []))
    return 720, codec.field(1, 0) + furniture + unlocked, 0


def _allowed_dorm_avatars(state):
    owned = {avatar['id'] for avatar in state['avatars'] if avatar.get('star')}
    stigmata = ROWS['StigmataData']
    owned_sets = {stigmata[item['id']]['setID'] for item in state['stigmata'] if item['id'] in stigmata}
    avatars = {int(aid) for aid, memoir in HOME_RULES['avatar_memoirs'].items()
               if memoir['initial'] or int(aid) in owned}
    avatars.update(int(aid) for aid, memoir in HOME_RULES['stigmata_memoirs'].items()
                   if memoir['initial'] or (memoir['set_id'] and memoir['set_id'] in owned_sets))
    return avatars.intersection(DORM_CATALOG['avatars'])


def set_avatars(save, body, codec, catalog):
    failure = 712, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
    except ValueError:
        return failure
    if set(req) != {1, 2} or len(req[1]) != 1 or not isinstance(req[1][0], int):
        return failure
    house_id = req[1][0]

    with save.lock:
        state = deepcopy(save.reload())
        houses = _houses(state)
        hmeta = houses.get(str(house_id))
        if hmeta is None:
            return failure
        valid_rooms = {str(r) for r in hmeta.get('rooms', [])}

        changes = {}
        for raw in req[2]:
            if not isinstance(raw, bytes):
                return failure
            try:
                room = codec.decode(raw)
                avatars = codec.numeric_list(room, 2)
            except ValueError:
                return failure
            if set(room) - {1, 2} or len(room.get(1, [])) != 1:
                return failure
            room_key = str(room[1][0])
            room_cfg = DORM_CATALOG['rooms'].get(room_key)
            if (room_cfg is None or room_key not in valid_rooms or room_key in changes
                    or len(avatars) > room_cfg['avatar_limit']):
                return failure
            changes[room_key] = avatars

        dorm = state.setdefault('dormitory', {})
        previous = dorm.get('room_avatars', {})
        rooms = {**previous, **changes}
        allowed = _allowed_dorm_avatars(state)
        counts = Counter(aid for avatars in rooms.values() for aid in avatars)
        if any(count > 1 for count in counts.values()):
            return failure
        if any(aid not in allowed and aid not in previous.get(room, ()) for room, ids in changes.items() for aid in ids):
            return 712, codec.field(1, 4), 4
        dorm['room_avatars'] = rooms
        replace_state(save, state)
    return 712, codec.field(1, 0), 0


def avatar_roll(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        ids = codec.numeric_list(req, 1)
    except ValueError:
        return 744, codec.field(1, 1), 1
    if set(req) - {1}:
        return 744, codec.field(1, 1), 1
    is_all = not ids or 0 in ids
    eligible = _allowed_dorm_avatars(save.reload())
    if not is_all:
        eligible.intersection_update(ids)
    rows = b''.join(codec.field(2, codec.field(1, i) + codec.field(2, 0) + codec.field(4, 1))
                    for i in sorted(eligible))
    return 744, codec.field(1, 0) + rows + codec.field(3, int(is_all)), 0


def _collect_progress(state, now):
    island = state.get('island', {})
    level = int(island.get('cabin_levels', {}).get(COLLECT_CABIN, 1))
    levels = HOME_RULES['collect_levels']
    cfg = levels[str(max(1, min(len(levels), level)))]
    bonuses = Counter()
    for node in cabin_tech_nodes(state, COLLECT_CABIN).values():
        if level >= node['UnlockLevel']:
            bonuses[node['AbilityType']] += node['Argument1']
    interval = cfg['interval_seconds']
    started = int(island['collect_started_at'])
    elapsed = max(0, now - started)
    ticks, remainder = divmod(elapsed, interval)
    rate = cfg['scoin_per_hour'] + bonuses[7]
    capacity = (cfg['storage'] + bonuses[8]) * 3600
    saved = int(island.get('collect_saved_units', 0))
    units = min(max(saved, capacity), saved + ticks * interval * rate)
    tick_at = max(started, now - remainder)
    return units, tick_at, tick_at + interval


def settle_collect_progress(state, now):
    island = state['island']
    if 'collect_started_at' in island:
        units, tick_at, _ = _collect_progress(state, now)
        island.update(collect_started_at=tick_at, collect_saved_units=units)


def collect_query(save, body, codec, catalog):
    if body:
        return 184, codec.field(1, 1), 1
    with save.lock:
        state = save.reload()
        started_at = state.get('island', {}).get('collect_started_at')
        now = int(time.time())
        if started_at is None:
            state = deepcopy(state)
            state.setdefault('island', {})['collect_started_at'] = started_at = now
            replace_state(save, state)
        units, _, next_time = _collect_progress(state, now)
    return 184, codec.field(1, 0) + codec.field(2, units // 3600) + codec.field(3, next_time), 0


def collect(save, body, codec, catalog):
    failure = 182, codec.field(1, 1), 1
    if body:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        island = state.get('island', {})
        started_at = island.get('collect_started_at')
        if started_at is None:
            return failure
        now = int(time.time())
        units, tick_at, _ = _collect_progress(state, now)
        amount = units // 3600
        if not amount:
            return failure
        try:
            payout = grant_earned(state, {'scoin': amount}, catalog, codec)
            amount = codec.decode(payout).get(2, [0])[0]
        except ValueError:
            return failure
        if not amount:
            return failure
        island.update(collect_started_at=tick_at, collect_saved_units=units - amount * 3600)
        from modules29 import daily
        daily.record_action(state, 181)
        from modules29 import story_missions
        story_missions.record_event(state, 52)
        replace_state(save, state)
    return 182, codec.field(1, 0) + codec.field(2, amount) + codec.field(3, 0), 0


def guide_reward(save, body, codec, catalog):
    from modules29.onboarding import pay
    failure = 186, codec.field(1, 1), 1
    request = codec.decode(body)
    if set(request) != {1} or len(request[1]) != 1 or type(request[1][0]) is not int:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        try:
            wire_reward = pay(state, request[1][0], codec, catalog)
        except ValueError:
            return failure
        replace_state(save, state)
    return 186, codec.field(1, 0) + codec.field(2, wire_reward), 0
