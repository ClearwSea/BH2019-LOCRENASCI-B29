"""Dirac interference. Human exposure runs on sampled online time."""
from modules29 import abyss_war as limits

ITEM = 150010
# OWEndlessInvade.BuffList for the seven invasion presets used by 1252.
BUFFS = {
    1: (100, 102, 109, 111, 114, 117),
    22: (100, 102, 109, 111, 114, 117),
    43: (130, 132, 139, 141, 144, 147),
    71: (150, 153, 161, 163, 166, 169),
    103: (180, 183, 194, 196, 199, 202),
    158: (210, 213, 223, 225, 228, 231),
    228: (250, 253, 263, 265, 268, 271),
}


# OWEndlessInvadeBuff. Level, two specific suit/star checks, combined level,
# and class-4 requirement. Buff slots 4 and 6 count mech and all attributes.
CONDITIONS = {
    1: (30, (302, 2), (201, 2), 150, 1),
    22: (30, (302, 2), (201, 2), 150, 1),
    43: (40, (101, 2), (201, 2), 180, 1),
    71: (45, (101, 3), (201, 3), 225, 1),
    103: (60, (101, 4), (201, 3), 300, 2),
    158: (70, (101, 4), (213, 4), 400, 2),
    228: (75, (101, 5), (301, 5), 450, 2),
}


def team_buffs(preset, team, avatars, catalog):
    meta = {v['avatarID']: v for v in catalog['growth']['records']['AvatarData']}
    owned = {v['id']: v for v in avatars if v['id'] in team}
    level, first, second, total, swords = CONDITIONS[preset]
    qualified = [i for i in team if owned[i]['level'] >= level]
    attributes = [meta[i]['attribute'] for i in qualified]
    checks = [i in qualified and owned[i]['star'] >= stars for i, stars in (first, second)]
    checks.extend((sum(v['level'] for v in owned.values()) >= total,
                   attributes.count(3) >= 2,
                   sum(meta[i]['initialWeapon'] == 20121 for i in team) >= swords,
                   {1, 2, 3}.issubset(attributes)))
    return [buff for buff, enabled in zip(BUFFS[preset], checks) if enabled]


def supply(actor, bosses):
    # Count floors, not monster IDs. A GM bracket change must not mint another set.
    keys = actor.setdefault('sea_supply', [])
    for floor, gid in enumerate([None, *bosses]):
        if floor in keys or (floor and gid not in actor['finish_monster_group_list']):
            continue
        keys.append(floor)
        items = actor.setdefault('items', {})
        items[str(ITEM)] = items.get(str(ITEM), 0) + 1


def report(rt, victim, event, kind, now):
    source = event['invader_id']
    row = dict(uid=source if kind == 4 else victim, type=kind, item_id=ITEM,
               target_id=victim if kind == 4 else source, from_who=source,
               invasion_id=event['invasion_id'], battle_id=event.get('battle_id', 0),
               score=event['sub_score'], time=now)
    rt['war_info_list'] = (rt.get('war_info_list', []) + [row])[-60:]
    rt['sea_seq'] = rt.get('sea_seq', 0) + 1


def clear(rt, uid, actor, event, when):
    actor['invasions'].remove(event)
    refund = event['sub_score']
    if refund:
        actor['score'] += refund
        actor['score_time'] = when
        actor['max_score'] = max(actor['score'], actor['max_score'])
    report(rt, uid, event, 6, when)
    return refund


def settle(rt, uid, actor, now):
    # Bots use world time. Incoming events pause on disconnect and GM mode switches.
    for event in list(actor.get('invasions', ())):
        if 'deadline' in event and not event.get('charged'):
            event['active_time'] = now + max(0, event['deadline'] - rt.get('sea_seconds', 0))
        at = event.get('active_time', 0)
        remove = event.get('remove_at', rt['end'] + 1)
        if at <= now and at <= remove and not event.get('charged', event.get('sub_score', 0) > 0):
            if 'amount' not in event:
                continue
            amount = min(actor['score'], event['amount'])
            event.update(charged=True, sub_score=amount)
            actor['score'] -= amount
            if amount:
                actor['score_time'] = at
            report(rt, uid, event, 5, at)
        if remove <= now:
            clear(rt, uid, actor, event, remove)


def roster(rt, me):
    return {me: rt, **{b['uid']: b for b in rt.get('sea_bots', ())}}


def launch(rt, me, sender, victim, now, cfg, duration, buffs=()):
    if now + duration >= rt['end']:
        return 9, 0
    actors = roster(rt, me)
    src, dst = actors.get(sender), actors.get(victim)
    if not src or not dst or sender == victim or src.get('pinned') or dst.get('pinned'):
        return 4, 0
    if not src.get('items', {}).get(str(ITEM), 0):
        return 2, 0
    order = sorted(actors, key=lambda k: (-actors[k]['score'], actors[k]['score_time'], k))
    if abs(order.index(sender) - order.index(victim)) > 3:
        return 6, 0
    events = dst.setdefault('invasions', [])
    if len(events) >= 3 or any(v['invader_id'] == sender for v in events):
        return 7, 0
    eid = rt['next_unique_id']
    rt['next_unique_id'] += 1
    src['items'][str(ITEM)] -= 1
    event = dict(id=eid, invader_id=sender, invasion_id=cfg['invadeID'], battle_id=0,
                 active_time=now + duration, sub_score=0, amount=cfg['invadeScore'], buff_list=list(buffs))
    if victim == me:
        event['deadline'] = rt.get('sea_seconds', 0) + duration
    else:
        # Offline response windows. Casual captains may leave the penalty in place.
        delay = {'冲榜': 1200, '复仇': 2400, '保级': 5400, '普通': 9000, '偷榜': 10800}.get(dst['kind'])
        if delay:
            event['remove_at'] = now + delay
        if dst['kind'] == '复仇':
            dst['revenge'] = [sender, rt.get('sea_seconds', 0) + 120]
    events.append(event)
    report(rt, victim, event, 4, now)
    return 0, eid


def act(rt, shared, me, now, cfg, duration):
    t = rt.get('sea_seconds', 0)
    if (limits.mode_for(shared) == 'peace' or rt.get('active_battle') or not rt['max_score']
            or now >= rt['end'] or t < rt.get('sea_next', 180)):
        return
    rt['sea_next'] = t + 300
    actors = roster(rt, me)
    order = sorted(actors, key=lambda k: (-actors[k]['score'], actors[k]['score_time'], k))
    turn = rt.get('sea_turn', 0)
    rt['sea_turn'] = turn + 1
    eligible = limits.eligible(shared, ITEM) and not rt['invasions'] and rt['score'] > 0
    ready = [b for b in rt['sea_bots'] if b['score'] and not b['pinned'] and b['items'].get(str(ITEM))]
    ready.sort(key=lambda b: (b.get('revenge', [0, t+1])[1] > t,
                              abs(order.index(me) - order.index(b['uid'])) if turn % 2 == 0
                              else (b['uid'] + turn) % 19))
    for bot in ready:
        uid = bot['uid']
        enemy, due = bot.get('revenge', [0, t+1])
        targets = [k for k in order if k != uid and actors[k]['score'] and not actors[k].get('pinned')
                   and abs(order.index(k) - order.index(uid)) <= 3 and (k != me or eligible)]
        targets.sort(key=lambda k: (not (k == enemy and due <= t), (k == me) == bool(turn % 2),
                                    abs(order.index(k) - order.index(uid))))
        for target in targets:
            if launch(rt, me, uid, target, now, cfg, duration)[0] == 0:
                if target == me:
                    limits.record_hit(shared, ITEM)
                if target == enemy:
                    bot.pop('revenge', None)
                return
