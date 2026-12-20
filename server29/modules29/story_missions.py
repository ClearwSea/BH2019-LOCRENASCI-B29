"""2.9 ordinary story missions and the chapter/feature mainline steps."""
from collections import Counter
from copy import deepcopy
import json
import time
from pathlib import Path

from modules29 import battle_stage, presets_gm
from modules29.shop_supply import FRAGMENTS


CATALOG = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/story_missions.json').read_bytes())
LINEAR = CATALOG['linear']
STEPS = CATALOG['steps']
EQUIPMENT = {int(ident): meta for ident, meta in CATALOG['equipment'].items()}
ROWS = {r['id']: r for r in LINEAR + [r for step in STEPS for r in step['missions']]}
STEP_BY_MISSION = {r['id']: step['id'] for step in STEPS for r in step['missions']}
# Several initial forms and their first upgrade share the same integer rarity.
EVOLVED_FORMS = frozenset(r['evoID'] for table in ('WeaponData', 'StigmataData')
                          for r in presets_gm.ROWS[table].values() if r['evoID'])
AMBIGUOUS_EVOLUTIONS = frozenset(
    mid for mid, row in ROWS.items() if row['way'] == 224
    and any(str(main) == row['arg'] and rarity >= row['param'] and ident not in EVOLVED_FORMS
            for ident, (main, rarity) in EQUIPMENT.items()))
# Commit evidence even for groups beyond the first mandatory gate. Only
# objectives whose evidence can be lost need a separate receipt.
REVERSIBLE_IDS = frozenset(mid for mid in STEP_BY_MISSION
                           if ROWS[mid]['way'] in (25, 37, 75, 164, 172, 188, 213, 223, 224, 225, 262, 265, 335, 365)
                           or (ROWS[mid]['way'] == 180 and ROWS[mid]['param'] >= 200000))
EVENT_WAYS = {20, 21, 25, 37, 51, 52, 53, 124, 266, 331, 332, 337, 342, 350}
EVENT_LIMITS = {}
# Tutorial 9802 uses acquisition history even after spending the fragments.
EVENT_LIMITS[213, 7521] = 6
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


def _stage_done(state, access):
    result = set(access.cleared)
    main = battle_stage.main_catalog()['stages']
    for saved in state.get('stages', ()):
        sid = saved['id']
        if str(sid) in main:
            continue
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
        if way == 224 and (item['id'] not in EVOLVED_FORMS or rarity < param):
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
        return max(state.get('story_arena_best', 0), _arena_total(state))
    if way == 75:
        from modules29 import endless, ow_endless

        for key, metric, groups in (
            ('endless_runtime', 'max_progress', endless.GROUPS_BY_LEVEL),
            ('ow_endless_runtime', 'max_score', ow_endless.GROUPS_BY_LEVEL),
        ):
            rt = state.get(key, {})
            previous = rt.get('last_reward', {})
            results = ((rt.get('group'), rt.get(metric, 0)),
                       (previous.get('group_level'), previous.get('progress_or_score', 0)))
            if any(value > 0 and groups.get(gid, {}).get('groupHardLevel', 0) >= param
                   for gid, value in results):
                return 1
        return 0
    if way == 262:
        defense = state.get('openworld', {}).get('mecha_defense', {})
        rating = defense.get('best_rating') or defense.get('last_rating', 0)
        return int(0 < rating <= param)
    if way in (104, 164, 265):
        ow = state.get('openworld', {})
        if way == 104:
            return int(param in ow.get('finish_story_ids', ()))
        mid = param if way == 164 else int(arg)
        progress_key = 'tech_level' if way == 164 else 'max_quest_level'
        world = ow.get('maps', {}).get(str(mid), {})
        value = world.get(progress_key, 0)
        return max(value, world.get('quest_level', 0)) if way == 265 else value
    # Conditions that lack durable evidence remain in progress.
    return 0


def _status(row, amount, claims):
    amount = min(row['target'], amount)
    if row['id'] in claims:
        return 5, row['target']
    return (3 if amount == row['target'] else 2), amount


def _arena_total(state):
    rt = state.get('exboss_runtime')
    if not isinstance(rt, dict) or not isinstance(rt.get('bosses'), dict):
        return 0
    total = sum(boss.get('score', 0) for boss in rt['bosses'].values() if isinstance(boss, dict))
    # Legacy resets retained milestone receipts but cleared individual scores.
    receipts = rt.get('claimed_score_rewards')
    if receipts:
        from modules29.exboss import SCORE_REWARDS
        for reward in SCORE_REWARDS:
            if reward['configId'] == rt.get('rank_id') and reward['ID'] in receipts:
                total = max(total, reward['score'])
    return total


def _recover_commissions(state):
    """Old receipts overlap event counters. Take a floor, never add them."""
    changed = False
    for key in ('1', '2'):
        jobs = state.get('openworld', {}).get('maps', {}).get(key, {}).get('active_quests', ())
        if not jobs:
            continue
        from modules29.openworld import ow_catalog, QUEST_FINISH, QUEST_CLOSE
        valid = ow_catalog()['quests']
        count = len({q['id'] for q in jobs if q.get('status') in (QUEST_FINISH, QUEST_CLOSE)
                     and valid.get(str(q.get('id')), {}).get('map_id') == int(key)})
        previous = state.get('story_mission_events', {}).get('266:' + key, 0)
        count = min(count, EVENT_LIMITS[266, int(key)])
        if count > previous:
            record_event(state, 266, int(key), count - previous)
            changed = True
    return changed


def _history(state):
    earned = REVERSIBLE_IDS.intersection(state.get('story_earned', ()))
    if not state.get('story_evolution_checked'):
        # A level-20 Colt (95356) exceeds the base form's level-15 cap.
        # This independent receipt survives selling the evolved weapon.
        colt = 95356 in earned or 95356 in state.get('mission_claims', ())
        earned = earned.difference(AMBIGUOUS_EVOLUTIONS)
        if colt:
            earned = earned.union({95355})
    return earned


def valid_mail(state, row):
    if row.get('void'):
        return False
    mid = row.get('story_mid')
    if mid not in AMBIGUOUS_EVOLUTIONS or mid in _history(state):
        return True
    return bool(_equipment_progress(ROWS[mid], None, state['weapons'] + state['stigmata'], {}))


def projection(state, *, history=None):
    """Return statuses and step lists using real gameplay facts and claim receipts."""
    claims = set(state.get('mission_claims', ()))
    earned = _history(state)
    level = state['main']['level']
    access = battle_stage.MainProgress(state)
    completed = _stage_done(state, access)
    avatars = {a['id']: a for a in state['avatars'] if a.get('star', 0)}
    equipment = state['weapons'] + state['stigmata']
    by_uid = {item['unique_id']: item for item in equipment}
    materials = Counter({m['id']: m['num'] for m in state['materials']})
    rows = {}
    active = []
    # Imported receipts can be ahead of a missing mandatory predecessor.
    # They count as finished without authorizing any following requests.
    finished = [step['id'] for step in STEPS if all(r['id'] in claims for r in step['missions'])]
    for row in LINEAR:
        mid = row['id']
        done = row['param'] in completed
        # The remade finale 10218 already has mission 10060. Keep genuine
        # legacy clears and receipts without offering a retired destination.
        if mid == 10062 and not done and mid not in claims:
            continue
        # A durable clear must remain payable even when the step UI hid earlier tasks.
        previous = row['previous']
        eligible = not previous or previous in claims
        if mid in (10005, 10010, 10013):
            eligible = eligible or done or ROWS[previous]['param'] in completed
        # JP UnlockUIData 3/4 require the first mission even in Doing state.
        # The step UI has no button for claiming old linear predecessors.
        if mid in (10009, 10051):
            # UnlockUIData 1/2/6/7 require Finish or Close.
            eligible = eligible or done
        elif mid in (11001, 12001):
            eligible = done or access.allows(battle_stage.stage_config(row['param']))
        if mid in claims or (level >= row['level'] and eligible):
            rows[mid] = _status(row, int(done), claims)
    # A later receipt on an old save proves the player has passed earlier
    # optional groups. Never bypass a mandatory gate based on a receipt.
    cursor = max(state.get('story_cursor', 1),
                 max((STEP_BY_MISSION.get(mid, 0) for mid in claims), default=0))
    blocked = False
    for step in STEPS:
        sid = step['id']
        statuses = {}
        for r in step['missions']:
            mid = r['id']
            if blocked and (mid not in REVERSIBLE_IDS or mid in claims or mid in earned):
                continue
            amount = (r['target'] if mid in earned or mid in claims else
                      _progress(state, r, completed, avatars, equipment, by_uid, materials))
            statuses[mid] = _status(r, amount, claims)
            if history is not None and mid in REVERSIBLE_IDS and statuses[mid][0] == 3:
                history.add(mid)
        if blocked:
            continue
        if all(status == 5 for status, _ in statuses.values()):
            rows.update(statuses)
            continue
        if level >= step['force_close_level']:
            # A skipped group is neither completed nor an obstacle. Later
            # earnings go to the mailbox instead of rewinding the JP step UI.
            if sid >= cursor and any(status == 3 for status, _ in statuses.values()):
                active.append(sid)
            rows.update({mid: value for mid, value in statuses.items() if value[0] != 2})
            continue
        active.append(sid)
        rows.update(statuses)
        if history is None:
            break
        blocked = True
    # A P6 claim may belong to a step the new progression has yet to reach.
    for mid in claims.intersection(ROWS):
        rows.setdefault(mid, (5, ROWS[mid]['target']))
    return rows, active, finished


def remember_earned(state):
    """Persist transient achievements and create late rewards in the same save."""
    if state.get('full_tech_preset') or not {'avatars', 'weapons', 'stigmata', 'materials'} <= state.keys():
        return False
    changed = _recover_commissions(state)
    total = _arena_total(state)
    if total > state.get('story_arena_best', 0):
        state['story_arena_best'] = total
        changed = True
    previous = set(state.get('story_earned', ()))
    earned = set(_history(state)).difference(state.get('mission_claims', ()))
    rows, active, _ = projection(state, history=earned)
    if not state.get('story_evolution_checked') and (
            AMBIGUOUS_EVOLUTIONS.intersection(previous | earned)
            or any(m.get('story_mid') in AMBIGUOUS_EVOLUTIONS for m in state.get('mail_list', ()))):
        for mail in state.get('mail_list', ()):
            if (not mail.get('claimed') and mail.get('story_mid') not in state.get('mission_claims', ())
                    and not valid_mail(state, mail)):
                # Retain the key so a stale client cannot redeem a different attachment.
                mail['void'] = True
        state['story_evolution_checked'] = True
        changed = True
    if previous != earned:
        state['story_earned'] = sorted(earned)
        changed = True
    current = active[0] if active else len(STEPS) + 1
    if current > state.get('story_cursor', 1):
        state['story_cursor'] = current
        changed = True
    pending = {m['story_mid'] for m in state.get('mail_list', ()) if 'story_mid' in m and not m.get('void')}
    for mid, (status, _) in rows.items():
        sid = STEP_BY_MISSION.get(mid)
        if not sid or sid >= current or status != 3 or mid in pending:
            continue
        # Only an expired group can have a payable objective behind current.
        mailbox = state.setdefault('mail_list', [])
        ident = max((m['id'] for m in mailbox), default=0) + 1
        spec = reward_spec(ROWS[mid]['reward'])
        text = f'已达成第{sid}组任务 {mid}。请领取补发奖励，背包空间不足时可稍后重试。'
        if spec.get('skill_point'):
            text += f"另含技能点 {spec['skill_point']}。"
        mailbox.append(dict(id=ident, type=1, time=int(time.time()), expire_time=0,
                            title=f'剧情任务补领 · 第{sid}组', sender='任务系统',
                            content=text, story_mid=mid, claimed=False, reward=spec))
        changed = True
    return changed


def visible(state):
    rows, active, finished = projection(state)
    # The JP client can render only one active step. Keep real receipts
    # visible, and never expose a second claim button for a mailed reward.
    current = active[:1]
    mailed = {m['story_mid'] for m in state.get('mail_list', ()) if 'story_mid' in m and valid_mail(state, m)}
    rows = {mid: value for mid, value in rows.items()
            if mid not in STEP_BY_MISSION or value[0] == 5 or
            (STEP_BY_MISSION[mid] in current and mid not in mailed)}
    return rows, current, finished


def snapshot(state, c):
    rows, active, finished = visible(state)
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


# Each of these story rewards has one equipment item. Check evolution forms
# too, so an upgraded weapon never looks like a lost first-clear reward.
GEAR_REWARDS = {mid: item for mid, row in ROWS.items()
                for item in row['reward'].get('items', ())
                if item[0] in presets_gm.ROWS['WeaponData'] or item[0] in presets_gm.ROWS['StigmataData']}


def repair_rewards(state, c):
    """One-time legacy gear reconciliation and retry of timed mission overflow."""
    from modules29.missions_mail import grant_reward_with_capacity
    changed = False
    pending = state.get('mission_pending')
    if pending:
        wire, rest = grant_reward_with_capacity(state, pending, None, c)
        if wire:
            if rest:
                state['mission_pending'] = rest
            else:
                del state['mission_pending']
            changed = True
    if state.get('full_tech_preset'):
        return changed
    receipts = set(state.get('mission_gear_delivered', ()))
    missing = set(state.get('mission_claims', ())).intersection(GEAR_REWARDS) - receipts
    if not missing:
        return changed
    owned = {i['id'] for i in state['weapons'] + state['stigmata']}
    for mid in sorted(missing):
        item = GEAR_REWARDS[mid]
        ident = item[0]
        table = presets_gm.ROWS['WeaponData' if ident in presets_gm.ROWS['WeaponData'] else 'StigmataData']
        while ident in table and ident not in owned:
            ident = table[ident]['evoID']
        if ident not in owned:
            # Older saves do not distinguish sale from capacity loss. Restore
            # one missing copy, never currency, and mark this check permanently.
            spec = reward_spec({'items': [item]})
            _, rest = grant_reward_with_capacity(state, spec, None, c)
            if rest:
                continue
            owned.add(item[0])
        receipts.add(mid)
        state['mission_gear_delivered'] = sorted(receipts)
        changed = True
    return changed


def record_claim(state, mid):
    if mid in GEAR_REWARDS:
        state.setdefault('mission_gear_delivered', []).append(mid)
    state.setdefault('mission_claims', []).append(mid)


def claim(save, mid, c, catalog):
    from modules29.missions_mail import grant_reward

    failure = 115, c.field(1, 3) + c.field(3, mid), 3
    with save.lock:
        state = deepcopy(save.reload())
        rows, _, _ = visible(state)
        if rows.get(mid, (0, 0))[0] != 3:
            return failure
        try:
            reward = ROWS[mid]['reward']
            if mid == 10005:
                # Starter card is reconciled independently, even when equipment is full.
                reward = {**reward, 'items': [i for i in reward['items'] if i[0] != 60201]}
            wire = grant_reward(state, reward_spec(reward), catalog, c)
        except ValueError:
            return failure
        record_claim(state, mid)
        presets_gm.replace_state(save, state)
        return 115, c.field(1, 0) + c.field(2, wire) + c.field(3, mid), 0
