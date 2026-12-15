"""Dirac league. Replay only scheduled encounters, in (time, slot) order."""
from heapq import heappop, heappush
from random import Random

from modules29 import abyss_rivals as rivals, sea_war


def route(table):
    return [gid for floor, boss in zip(table['monsterFloors'], table['bossGroups'])
            for gid in [*floor, boss]]


def credit(row, gid, points, bonus):
    cleared = row.setdefault('finish_monster_group_list', [])
    first = gid not in cleared
    if first:
        cleared.append(gid)
    improvement = max(0, bonus - row.get('boss_extra_score', 0))
    if improvement:
        row['boss_extra_score'] = bonus
    return first, (points if first else 0) + improvement


def _new(rt, uid, i, group, count):
    rng = Random(rivals._seed('sea', rt['begin'], rt['group'], uid, i))
    kind, login, curve = rivals._personality(rt, ('sea', uid), i)
    pinned = rt['group'] == 35 and i < 2
    strong = rt['group'] == 35 and i == 2
    if strong:
        kind, login, curve = '冲榜', .01, 1.9
    pace = rng.uniform(.44, .88) if kind != '偷榜' else rng.uniform(.92, .98)
    fraction = {'佛系': .28, '普通': .55, '保级': .65, '冲榜': .94,
                '复仇': .6, '偷榜': .84}[kind]
    goal = count if strong or pinned else min(count, int(count * (fraction + rng.uniform(0, .28))))
    attempts = 0 if pinned else rng.randint(2, 5)
    start, times = rivals._schedule(rt, goal, pace, login, curve, rt.get('legacy_pace'))
    for j in range(attempts):
        times.append(times[goal - 1] + (rt['end'] - 1 - times[goal - 1]) * (j + 1) // attempts)
    cap = group['extraScore']
    best = cap if pinned else rng.randint(955 if strong else 350, 990) * cap // 1000
    return dict(uid=rivals.FIRST_BOT_UID + i, kind=kind, pinned=pinned, goal=goal,
                login=start, times=times, cursor=0, score=0, max_score=0,
                score_time=rt['begin'], finish_monster_group_list=[],
                bonuses=[max(0, best - rng.randrange(0, 260)) for _ in times[:-1]] + [best])


def advance(rt, uid, group, table, points, now):
    key = [uid, rt['begin'], rt['group'], table['areaScoreConfigID']]
    path = route(table)
    if rt.get('sea_key') != key:
        rt['sea_key'] = key
        rt['sea_bots'] = [_new(rt, uid, i, group, len(path)) for i in range(19)]
    bots = rt['sea_bots']
    queue = []

    def enqueue(i, bot):
        n = bot['cursor']
        if n < len(bot['times']):
            when = rt['begin'] if bot['pinned'] else bot['times'][n]
            if when <= now:
                heappush(queue, (when, i))

    for i, bot in enumerate(bots):
        enqueue(i, bot)
    for i, bot in enumerate(bots):
        for event in bot.get('invasions', ()):
            for at in (event['active_time'], event.get('remove_at', rt['end'] + 1)):
                if at <= now:
                    heappush(queue, (at, i - len(bots)))
    while queue:
        when, i = heappop(queue)
        if i < 0:
            sea_war.settle(rt, bots[i]['uid'], bots[i], when)
            continue
        bot = bots[i]
        n = bot['cursor']
        bot['cursor'] += 1
        if n >= bot['goal']:
            # Estimate the boundary from rival standings only, even at settlement.
            rank = 1 + sum((-b['score'], b['score_time'], b['uid']) <
                           (-bot['score'], bot['score_time'], bot['uid']) for b in bots)
            defend = group['demoteRank'] - 1
            target = (defend if bot['kind'] == '保级' and defend < 20
                      else group['promoteRank'] or min(3, defend))
            if rank <= target and bot['kind'] not in ('冲榜', '偷榜'):
                enqueue(i, bot)
                continue
        gid = path[min(len(bot['finish_monster_group_list']), len(path) - 1)]
        bonus = bot['bonuses'][n] if gid == path[-1] else 0
        _, delta = credit(bot, gid, points[gid], bonus)
        if delta:
            bot['score'] += delta
            bot['max_score'] = max(bot['score'], bot['max_score'])
            bot['score_time'] = rt['begin'] - 2 + i if bot['pinned'] else when
        enqueue(i, bot)
    for bot in bots:
        sea_war.supply(bot, table['bossGroups'])
    return bots
