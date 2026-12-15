"""2.9 ordinary story missions and the chapter/feature mainline steps."""
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path

from modules29 import battle_stage, presets_gm
from modules29.shop_supply import FRAGMENTS


CATALOG = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/story_missions.json').read_bytes())
LINEAR = CATALOG['linear']
STEPS = CATALOG['steps']
EQUIPMENT = {int(ident): meta for ident, meta in CATALOG['equipment'].items()}
ROWS = {r['id']: r for r in LINEAR + [r for step in STEPS for r in step['missions']]}
EVENT_WAYS = {20, 21, 25, 37, 51, 52, 53, 124, 266, 331, 332, 337, 342, 350}
EVENT_LIMITS = {}
for row in ROWS.values():
    way, param = row['way'], row['param']
    if way in EVENT_WAYS:
        if way == 266:
            param = int(row['arg'])
        key = (way, param)
        EVENT_LIMITS[key] = max(row['target'], EVENT_LIMITS.get(key, 0))
    elif way == 213:
        for item in row['arg'].split(','):
            key = (way, int(item))
            EVENT_LIMITS[key] = max(row['target'], EVENT_LIMITS.get(key, 0))


def record_event(state, way, param=0, amount=1):
    """Record a committed game action on the producer's uncommitted state."""
    if type(amount) is not int or amount < 1:
        raise ValueError('invalid mission event amount')
    limit = EVENT_LIMITS.get((way, param))
    if limit is None:
        return
    key = f'{way}:{param}'
    events = state.setdefault('story_mission_events', {})
    events[key] = min(limit, events.get(key, 0) + amount)


def record_acquisition(state, item_id, count):
    # Called only on successful grants. The mission table bounds all counters.
    record_event(state, 213, item_id, count)


def _stage_done(state):
    result = set()
    for saved in state.get('stages', ()):
        sid = saved['id']
        stage = battle_stage.stage_config(sid)
        if stage and saved.get('progress', 0) >= stage['maxProgress']:
            result.add(sid)
    return result


def _numbers(arg):
    return {int(part) for part in arg.split(',') if part}


def _equipment_progress(row, avatar, equipment, by_uid):
    way, param = row['way'], row['param']
    targets = _numbers(row['arg'])
    if way == 225:
        if not avatar:
            return 0
        slots = [avatar.get('weapon_unique_id')]
        slots.extend(avatar.get(f'stigmata_unique_id_{n}') for n in range(1, 4))
        equipment = [by_uid[uid] for uid in slots if uid in by_uid]
    result = set()
    for item in equipment:
        main_id, rarity = EQUIPMENT.get(item['id'], (0, 0))
        if main_id not in targets:
            continue
        if way == 223 and item.get('level', 1) < param:
            continue
        if way == 224 and rarity < param:
            continue
        result.add(main_id)
    return len(result)


def _progress(state, row, completed, avatars, equipment, by_uid, materials):
    way, param, arg = row['way'], row['param'], row['arg']
    mid = row["id"]
    # Use durable stage receipts so older offline clears also qualify.
    if mid in (95311,95328,95442,95591):
        return int({95311:10104,95328:10106,95442:20104,95591:10110}[mid] in completed)
    if mid in (95493,95590):
        return int({20104,20107,20108} <= completed)
    if way == 180:
        return int(param in completed)
    if way == 171:
        return state['main']['level']
    if way in (25, 37):
        selected = (avatars.get(param, {}),) if way == 25 else avatars.values()
        levels = sum(sub['level'] for a in selected for skill in a.get('skill_list', ())
                     for sub in skill.get('sub_skill_list', ()) if not sub.get('is_mask'))
        return max(levels, state.get('story_mission_events', {}).get(f'{way}:{param}', 0))
    if way in EVENT_WAYS:
        key = f'{way}:{int(arg) if way == 266 else param}'
        return state.get('story_mission_events', {}).get(key, 0)
    avatar = avatars.get(param, {})
    if way in (24, 26):
        return avatar.get('star', 0) if way == 24 else avatar.get('level', 0)
    if way == 38:
        return sum(a['star'] >= param for a in avatars.values())
    if way == 334:
        return sum(a.get('level', 0) >= param for a in avatars.values())
    if way in (223, 224, 225):
        return _equipment_progress(row, avatar, equipment, by_uid)
    if way == 365:
        owned = state['weapons'] if arg == '3' else state['stigmata']
        return sum(item.get('level', 1) >= param for item in owned)
    if way == 213:
        counts = []
        events = state.get('story_mission_events', {})
        fragment_counts = {a['id']: a.get('fragment', 0) for a in state['avatars']}
        for item in _numbers(arg):
            if item in FRAGMENTS:
                aid = FRAGMENTS[item]['avatar']
                # Legacy unlocked characters count as one acquisition, never as
                # a guessed number of fragments spent on unlock or promotion.
                held = max(fragment_counts.get(aid, 0), int(aid in avatars))
            else:
                held = materials[item]
            counts.append(max(held, events.get(f'213:{item}', 0)))
        return sum(counts)
    if way == 188:
        return state.get('dormitory', {}).get('facility_levels', {}).get(str(param), 0)
    if way == 335:
        return state.get('island', {}).get('cabin_levels', {}).get(str(param), 0)
    if way == 172:
        return sum(boss.get('score', 0) for boss in state.get('exboss_runtime', {}).get('bosses', {}).values())
    if way == 75:
        from modules29.endless import GROUPS_BY_LEVEL

        rt = state.get('endless_runtime', {})
        previous = rt.get('last_reward', {})
        completed_tiers = {gid for gid, floors in
                           ((rt.get('group'), rt.get('max_progress', 0)),
                            (previous.get('group_level'), previous.get('progress_or_score', 0))) if floors > 0}
        return int(any(GROUPS_BY_LEVEL.get(gid, {}).get('groupHardLevel', 0) >= param
                       for gid in completed_tiers))
    if way == 262:
        rating = state.get('openworld', {}).get('mecha_defense', {}).get('last_rating', 0)
        return int(0 < rating <= param)
    if way in (104, 164, 265):
        ow = state.get('openworld', {})
        if way == 104:
            return int(param in ow.get('finish_story_ids', ()))
        mid = param if way == 164 else int(arg)
        progress_key = 'tech_level' if way == 164 else 'max_quest_level'
        return ow.get('maps', {}).get(str(mid), {}).get(progress_key, 0)
    # Conditions that lack durable evidence remain in progress.
    return 0


def _status(row, amount, claims):
    amount = min(row['target'], amount)
    if row['id'] in claims:
        return 5, row['target']
    return (3 if amount == row['target'] else 2), amount


def projection(state):
    """Return statuses and step lists using real gameplay facts and claim receipts."""
    claims = set(state.get('mission_claims', ()))
    level = state['main']['level']
    completed = _stage_done(state)
    avatars = {a['id']: a for a in state['avatars'] if a.get('star', 0)}
    equipment = state['weapons'] + state['stigmata']
    by_uid = {item['unique_id']: item for item in equipment}
    materials = Counter({m['id']: m['num'] for m in state['materials']})
    rows = {}
    active, finished = [], []
    for row in LINEAR:
        mid = row['id']
        done = row['param'] in completed
        # The remade finale 10218 already has mission 10060. Keep genuine
        # legacy clears and receipts without offering a retired destination.
        if mid == 10062 and not done and mid not in claims:
            continue
        eligible = not row['previous'] or row['previous'] in claims
        # JP UnlockUIData 3/4 require the first mission even in Doing state.
        # The step UI has no button for claiming old linear predecessors.
        if mid in (10009, 10051):
            # UnlockUIData 1/2/6/7 require Finish or Close.
            eligible = eligible or done
        elif mid == 11001:
            eligible = eligible or 10206 in completed or done
        elif mid == 12001:
            cfg = battle_stage.stage_config(row['param'])
            eligible = done or (level >= cfg['unlockPlayerLevel'] and
                                all(s in completed for s in cfg['preLevelID']))
        if mid in claims or (level >= row['level'] and eligible):
            rows[mid] = _status(row, int(done), claims)
    for step in STEPS:
        sid = step['id']
        statuses = {r['id']: _status(r, _progress(state, r, completed, avatars, equipment, by_uid, materials), claims)
                    for r in step['missions']}
        if all(status == 5 for status, _ in statuses.values()):
            finished.append(sid)
            rows.update(statuses)
            continue
        if level >= step['force_close_level']:
            # Expired requirements do not block later steps. Already earned
            # rewards stay payable, including on saves upgraded from P6.
            claimable = any(status == 3 for status, _ in statuses.values())
            (active if claimable else finished).append(sid)
            rows.update({mid: value for mid, value in statuses.items() if value[0] != 2})
            continue
        active.append(sid)
        rows.update(statuses)
        break
    # A P6 claim may belong to a step the new progression has yet to reach.
    for mid in claims.intersection(ROWS):
        rows.setdefault(mid, (5, ROWS[mid]['target']))
    return rows, active, finished


def snapshot(state, c):
    rows, active, finished = projection(state)
    # JP renders only the last active group, with no way to open the others.
    # Present the oldest payable group until its receipts arrive. Keep all
    # saved receipts, including ones ahead of this group on migrated saves.
    if active:
        current = active[0]
        active = [current]
        finished = [sid for sid in finished if sid < current]
        for group in STEPS:
            if group['id'] > current:
                for task in group['missions']:
                    if rows.get(task['id'], (0,))[0] != 5:
                        rows.pop(task['id'], None)
    out = bytearray()
    for mid, (status, amount) in rows.items():
        out.extend(c.field(2, c.field(1, mid) + c.field(2, status) + c.field(3, amount)))
    step = c.field(1, 1)
    step += b''.join(c.field(2, sid) for sid in active)
    step += b''.join(c.field(3, sid) for sid in finished)
    out.extend(c.field(11, step))
    return bytes(out)


def reward_spec(reward):
    spec = {key: value for key, value in reward.items() if key != 'items'}
    items = []
    for item_id, level, count in reward.get('items', ()):
        kind = battle_stage._classify_item(item_id)
        if kind is None:
            raise ValueError(f'unknown story reward item: {item_id}')
        item = {'kind': kind, 'id': item_id, 'count': count}
        if kind in ('weapon', 'stigmata') and level:
            item['level'] = level
        items.append(item)
    if items:
        spec['items'] = items
    return spec


def claim(save, mid, c, catalog):
    from modules29.missions_mail import grant_earned

    failure = 115, c.field(1, 3) + c.field(3, mid), 3
    with save.lock:
        state = deepcopy(save.reload())
        rows, _, _ = projection(state)
        if rows.get(mid, (0, 0))[0] != 3:
            return failure
        try:
            wire = grant_earned(state, reward_spec(ROWS[mid]['reward']), catalog, c)
        except ValueError:
            return failure
        state.setdefault('mission_claims', []).append(mid)
        presets_gm.replace_state(save, state)
        return 115, c.field(1, 0) + c.field(2, wire) + c.field(3, mid), 0
