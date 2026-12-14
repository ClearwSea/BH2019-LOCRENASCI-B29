"""Memory Arena (ExBoss) full battle, lock, tier progression, score reward & rank runtime."""
from copy import deepcopy
import json
from pathlib import Path

from modules29 import daily, local_modes, missions_mail, presets_gm
from modules29.shop_supply import AVATARS, FRAGMENTS

_FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'
CATALOG = json.loads((_FIXTURES / 'exboss_catalog.json').read_text(encoding='utf8'))
CONFIGS = {int(c['ID']): c for c in CATALOG['configs']}
MONSTERS = {int(k): v for k, v in CATALOG['monsters'].items()}
SCORE_REWARDS = sorted(
    [r for r in CATALOG['score_rewards'] if int(r.get('scheduleId', 0)) == 0],
    key=lambda r: (int(r['configId']), int(r['score']), int(r['ID'])),
)
REWARDS = {int(k): v for k, v in CATALOG['rewards'].items()}


def _is_valid_runtime(rt) -> bool:
    return (
        isinstance(rt, dict)
        and isinstance(rt.get('begin'), int)
        and isinstance(rt.get('end'), int)
        and isinstance(rt.get('rank_id'), int)
        and isinstance(rt.get('roots'), list)
        and isinstance(rt.get('bosses'), dict)
    )


def _reward_spec_from_catalog(reward_id: int) -> dict | None:
    row = REWARDS.get(int(reward_id))
    if not row:
        raise ValueError('missing reward')
    spec = {
        k: int(row[k])
        for k in ('exp', 'scoin', 'hcoin', 'stamina', 'friends_point')
        if int(row.get(k, 0)) > 0
    }
    items = []
    for item in row.get('items', []):
        ident = int(item['id'])
        count = int(item['num'])
        if not ident or count < 1:
            raise ValueError('invalid reward item')
        kinds = [
            kind
            for kind, table in (
                ('material', presets_gm.ROWS['MaterialData']),
                ('weapon', presets_gm.ROWS['WeaponData']),
                ('stigmata', presets_gm.ROWS['StigmataData']),
                ('avatar_fragment', FRAGMENTS),
                ('avatar_card', AVATARS),
            )
            if ident in table
        ]
        if len(kinds) != 1:
            raise ValueError('unknown reward item')
        items.append({'kind': kinds[0], 'id': ident, 'count': count})
    if items:
        spec['items'] = items
    return spec


def _ensure_runtime(state: dict, now=None):
    """Return (runtime_dict, schedule_dict, status_tag).

    status_tag is 'ok', 'unavailable' (e.g. level < 38), or 'malformed'
    (existing non-runtime exboss_runtime blob).
    """
    existing = state.get('exboss_runtime')
    if existing is not None and not _is_valid_runtime(existing):
        return None, None, 'malformed'
    if not isinstance(state.get('main'), dict) or 'level' not in state['main']:
        return None, None, 'unavailable'

    projection = local_modes.exboss(state, now)
    if projection is None:
        return None, None, 'unavailable'
    sched, info = projection
    begin = int(sched['begin_time'])
    end = int(sched['end_time'])
    rank_id = int(info['boss_info']['rank_id'])
    roots = [int(row['boss_id']) for row in info['boss_info']['boss_id_list']]
    today = daily.business_date().isoformat()

    rt = existing
    if (
        rt is None
        or rt.get('begin') != begin
        or rt.get('end') != end
        or rt.get('rank_id') != rank_id
        or rt.get('roots') != roots
    ):
        rt = {
            'begin': begin,
            'end': end,
            'rank_id': rank_id,
            'schedule_id': 0,
            'roots': list(roots),
            'day': today,
            'enter_times': 0,
            'bosses': {
                str(root): {
                    'boss_id': root,
                    'score': 0,
                    'avatars': [],
                    'weapons': [],
                    'stigmata': [],
                    'last_avatars': [],
                }
                for root in roots
            },
            'claimed_score_rewards': [],
            'active': None,
            'last_end': None,
        }
        state['exboss_runtime'] = rt
    else:
        if rt.get('day') != today:
            rt['day'] = today
            rt['enter_times'] = 0
            rt['active'] = None
        rt.setdefault('claimed_score_rewards', [])
        rt.setdefault('active', None)
        rt.setdefault('last_end', None)
    return rt, sched, 'ok'


def schedule(save, body, codec, catalog):
    """608 GetExBossScheduleReq -> 609 GetExBossScheduleRsp."""
    if body:
        req = codec.decode(body)
        if req:
            return 609, codec.field(1, 1), 1
    state = deepcopy(save.reload())
    rt, sched, status = _ensure_runtime(state)
    if status != 'ok':
        return 609, codec.field(1, 1), 1
    payload = (
        codec.field(1, 0)
        + codec.field(2, sched['begin_time'])
        + codec.field(3, sched['end_time'])
        + codec.field(4, sched['min_level'])
        + codec.field(5, sched['image_path'])
    )
    return 609, payload, 0


def info(save, body, codec, catalog):
    """610 GetExBossInfoReq -> 611 GetExBossInfoRsp."""
    if body:
        req = codec.decode(body)
        if req:
            return 611, codec.field(1, 1), 1
    state = deepcopy(save.reload())
    rt, _, status = _ensure_runtime(state)
    if status != 'ok':
        return 611, codec.field(1, 1), 1
    boss_info = bytearray()
    boss_info.extend(codec.field(1, int(rt['enter_times'])))
    boss_info.extend(codec.field(2, int(rt.get('schedule_id', 0))))
    boss_info.extend(codec.field(3, int(rt['rank_id'])))
    for root in rt['roots']:
        row = rt['bosses'][str(root)]
        entry = bytearray(codec.field(1, int(row['boss_id'])))
        for tag, key in ((3, 'avatars'), (4, 'weapons'), (5, 'stigmata')):
            for val in row.get(key, []):
                entry.extend(codec.field(tag, int(val)))
        entry.extend(codec.field(6, int(row.get('score', 0))))
        for val in row.get('last_avatars', []):
            entry.extend(codec.field(7, int(val)))
        boss_info.extend(codec.field(4, bytes(entry)))
    boss_info.extend(codec.field(5, int(rt.get('schedule_id', 0))))
    return 611, codec.field(1, 0) + codec.field(2, bytes(boss_info)), 0


def _encode_user_rank(codec, uid: int, score: int, rank_pos: int, nickname: str, avatar_id: int = 101, dress_id: int = 0) -> bytes:
    user = bytearray()
    user.extend(codec.field(1, int(uid)))
    user.extend(codec.field(2, int(score)))
    user.extend(codec.field(3, int(rank_pos)))
    user.extend(codec.field(4, str(nickname)))
    user.extend(codec.field(6, ''))
    if avatar_id:
        user.extend(codec.field(7, int(avatar_id)))
    if dress_id:
        user.extend(codec.field(8, int(dress_id)))
    return bytes(user)


def _build_leaderboard(state: dict, rt: dict, boss_id: int, my_score: int, rank_id: int | None = None):
    """1.9-aligned deterministic ExBoss leaderboard drawn from Abyss bot names.

    Top 3 of the highest ExBoss tier (高级区) are permanently locked to the
    exact same top 3 leaders as the Abyss top infinite bracket.
    """
    from random import Random
    from modules29 import endless

    uid = int(state['uid'])
    begin = int(rt['begin'])
    rank_id = int(rt['rank_id']) if rank_id is None else int(rank_id)
    max_tier = max(CONFIGS.keys()) if CONFIGS else 103
    is_top_tier = (rank_id == max_tier)

    pool = list(endless._endless_bot_names())
    name_rng = Random(endless._bot_seed(uid, begin, 'exboss', 'names'))
    name_rng.shuffle(pool)
    tier_offset = max(0, (rank_id - min(CONFIGS.keys())) * 16) if CONFIGS else 0
    picked = [pool[(tier_offset + i) % len(pool)] for i in range(19)]
    if is_top_tier:
        picked[:3] = list(endless._INFINITE_LEADERS)

    score_rng = Random(endless._bot_seed(uid, begin, rank_id, boss_id, 'exboss'))
    is_single_boss = (boss_id != 0)
    # Ceiling per boss (~31500) vs total 3-boss (~94500)
    ceiling = 31500 if is_single_boss else 94500
    base_floor = int(ceiling * (0.58 if is_top_tier else 0.42))
    span = max(1000, ceiling - base_floor)

    bot_scores = []
    # Locked top 3 for highest tier sit above realistic single-run scores so they stay #1-#3
    top_base = max(ceiling, my_score + 1200) if is_top_tier else ceiling
    for idx in range(19):
        if is_top_tier and idx < 3:
            sc = top_base - idx * score_rng.randint(80, 220)
        else:
            frac = 1.0 - (idx / 20.0)
            jitter = score_rng.randint(-450, 450)
            sc = max(1000, int(base_floor + span * (frac ** 1.15)) + jitter)
            if is_top_tier:
                sc = min(sc, top_base - 600)
        bot_scores.append(sc)
    bot_scores.sort(reverse=True)

    avatars_pool = (101, 201, 301, 401, 501, 601, 701, 102, 202, 302)
    entries = []
    for idx, (bname, bscore) in enumerate(zip(picked, bot_scores)):
        buid = 810000 + (rank_id % 10) * 1000 + idx + 1
        bav = avatars_pool[idx % len(avatars_pool)]
        entries.append({'uid': buid, 'score': bscore, 'nickname': bname, 'avatar_id': bav, 'dress_id': 0, 'is_me': False})

    main = state['main']
    my_av = int(main.get('assistant_avatar_id', 101) or 101)
    my_dress = 0
    av = next((a for a in state.get('avatars', []) if a.get('id') == my_av), None)
    if av and av.get('dress_id'):
        my_dress = int(av['dress_id'])

    if my_score > 0:
        if is_top_tier:
            # Player can never overtake the locked top 3 leaders in the highest tier
            ahead = 3 + sum(1 for e in entries[3:] if e['score'] >= my_score)
        else:
            ahead = sum(1 for e in entries if e['score'] >= my_score)
        my_rank = ahead + 1
        me_entry = {
            'uid': uid,
            'score': my_score,
            'nickname': str(main.get('nickname', 'Captain')),
            'avatar_id': my_av,
            'dress_id': my_dress,
            'is_me': True,
        }
        entries.insert(min(ahead, len(entries)), me_entry)
        entries = entries[:20]
    else:
        my_rank = 0

    for pos, e in enumerate(entries, 1):
        e['rank'] = pos
    return entries, my_rank, my_av, my_dress


def rank(save, body, codec, catalog):
    """627 GetExBossRankReq -> 628 GetExBossRankRsp."""
    req = codec.decode(body)
    if set(req) - {1, 2} or any(len(v) != 1 or not isinstance(v[0], int) for v in req.values()):
        return 628, codec.field(1, 1), 1
    state = deepcopy(save.reload())
    rt, _, status = _ensure_runtime(state)
    if status == 'malformed':
        return 628, codec.field(1, 1), 1
    if status != 'ok':
        return 628, codec.field(1, 3), 3
    req_rank_id = req[1][0] if (1 in req and req[1][0] > 0) else int(rt['rank_id'])
    if CONFIGS and req_rank_id not in CONFIGS:
        return 628, codec.field(1, 3), 3
    boss_id = req.get(2, [0])[0]
    if req_rank_id != int(rt['rank_id']):
        my_score = 0
    elif boss_id == 0:
        my_score = sum(int(rt['bosses'][str(r)].get('score', 0)) for r in rt['roots'])
    else:
        matched = next(
            (
                rt['bosses'][str(r)]
                for r in rt['roots']
                if int(r) == boss_id or int(rt['bosses'][str(r)]['boss_id']) == boss_id
            ),
            None,
        )
        my_score = int(matched.get('score', 0)) if matched is not None else 0

    entries, my_rank, my_av, my_dress = _build_leaderboard(state, rt, boss_id, my_score, rank_id=req_rank_id)
    rank_data = bytearray()
    rank_data.extend(codec.field(1, 1 if my_rank > 0 else 0))
    rank_data.extend(codec.field(2, my_rank))
    for e in entries:
        uwire = _encode_user_rank(codec, e['uid'], e['score'], e['rank'], e['nickname'], e['avatar_id'], e['dress_id'])
        rank_data.extend(codec.field(3, uwire))
    rank_data.extend(codec.field(4, my_score))
    reply = codec.field(1, 0) + codec.field(2, bytes(rank_data)) + codec.field(3, req_rank_id)
    if boss_id:
        reply += codec.field(5, boss_id)
    return 628, reply, 0


def begin(save, body, codec, catalog):
    """629 ExBossStageBeginReq -> 630 ExBossStageBeginRsp."""
    from modules29 import dispatch_jobs
    req = codec.decode(body)
    if set(req) - {1, 2}:
        return 630, codec.field(1, 1), 1
    team = codec.numeric_list(req, 1)
    boss_vals = req.get(2, [])
    if len(boss_vals) != 1 or not isinstance(boss_vals[0], int):
        return 630, codec.field(1, 1), 1
    boss_id = boss_vals[0]

    with save.lock:
        state = deepcopy(save.reload())
        rt, _, status = _ensure_runtime(state)
        if status != 'ok':
            return 630, codec.field(1, 1), 1
        owned = {a['id']: a for a in state.get('avatars', []) if a.get('star', 0)}
        root = next(
            (r for r in rt['roots'] if int(rt['bosses'][str(r)]['boss_id']) == boss_id),
            None,
        )
        if (
            root is None
            or dispatch_jobs.unavailable(state, team)
            or not 1 <= len(team) <= 3
            or len(set(team)) != len(team)
            or any(a not in owned for a in team)
        ):
            return 630, codec.field(1, 1), 1
        if rt.get('active'):
            active = rt['active']
            if active.get('team') == team and active.get('boss') == boss_id:
                return 630, codec.field(1, 0), 0
            return 630, codec.field(1, 1), 1
        cfg = CONFIGS.get(rt['rank_id'])
        max_times = int(cfg['challengeTimes']) if cfg else 4
        if int(rt['enter_times']) >= max_times:
            return 630, codec.field(1, 1), 1
        weapons = [int(owned[a].get('weapon_unique_id', 0) or 0) for a in team]
        stigmata = [
            int(owned[a].get(f'stigmata_unique_id_{slot}', 0) or 0)
            for a in team
            for slot in (1, 2, 3)
        ]
        weapon_set = {w for w in weapons if w}
        stig_set = {s for s in stigmata if s}
        team_set = set(team)
        for other in rt['roots']:
            if other == root:
                continue
            lock = rt['bosses'][str(other)]
            if (
                team_set & set(lock.get('avatars', []))
                or weapon_set & set(lock.get('weapons', []))
                or stig_set & set(lock.get('stigmata', []))
            ):
                return 630, codec.field(1, 1), 1
        rt['active'] = {
            'team': list(team),
            'boss': boss_id,
            'root': root,
            'weapons': sorted(weapon_set),
            'stigmata': sorted(stig_set),
        }
        rt['enter_times'] = int(rt['enter_times']) + 1
        presets_gm.replace_state(save, state)
    return 630, codec.field(1, 0), 0


def end(save, body, codec, catalog):
    """631 ExBossStageEndReq -> 632 ExBossStageEndRsp."""
    req = codec.decode(body)
    if set(req) - {1, 2, 3, 4, 5}:
        return 632, codec.field(1, 1), 1
    end_status_vals = req.get(1, [])
    boss_vals = req.get(4, [])
    score_vals = req.get(5, [0])
    if (
        len(end_status_vals) != 1
        or not isinstance(end_status_vals[0], int)
        or len(boss_vals) != 1
        or not isinstance(boss_vals[0], int)
        or len(score_vals) != 1
        or not isinstance(score_vals[0], int)
    ):
        return 632, codec.field(1, 1), 1
    end_status = end_status_vals[0]
    boss_id = boss_vals[0]
    score = score_vals[0]

    with save.lock:
        state = deepcopy(save.reload())
        rt, _, status = _ensure_runtime(state)
        if status != 'ok':
            return 632, codec.field(1, 1), 1
        active = rt.get('active')
        if not active:
            last = rt.get('last_end')
            if isinstance(last, dict) and last.get('request_hex') == body.hex():
                return 632, bytes.fromhex(last['response_hex']), 0
            return 632, codec.field(1, 1), 1
        if end_status not in (1, 2, 3, 4) or boss_id != active.get('boss'):
            return 632, codec.field(1, 1), 1

        reward_wires = []
        if end_status == 1:
            meta = MONSTERS.get(boss_id)
            if meta is None:
                return 632, codec.field(1, 1), 1
            row = rt['bosses'][str(active['root'])]
            row['score'] = max(int(row.get('score', 0)), score)
            row['avatars'] = list(active['team'])
            row['weapons'] = list(active['weapons'])
            row['stigmata'] = list(active['stigmata'])
            row['last_avatars'] = list(active['team'])
            next_boss = int(meta.get('BossNextId', 0) or 0)
            if next_boss and next_boss in MONSTERS:
                row['boss_id'] = next_boss
            total_score = sum(int(r.get('score', 0)) for r in rt['bosses'].values())
            claimed = rt.setdefault('claimed_score_rewards', [])
            for sr in SCORE_REWARDS:
                if int(sr['configId']) != int(rt['rank_id']):
                    continue
                if int(sr['score']) > total_score or int(sr['ID']) in claimed:
                    continue
                try:
                    spec = _reward_spec_from_catalog(int(sr['rewardId']))
                    wire = missions_mail.grant_earned(state, spec, catalog, codec)
                except ValueError:
                    return 632, codec.field(1, 1), 1
                if wire:
                    reward_wires.append(wire)
                claimed.append(int(sr['ID']))

        reply = codec.field(1, 0) + codec.field(2, end_status) + codec.field(3, boss_id)
        rt['active'] = None
        rt['last_end'] = {
            'request_hex': body.hex(),
            'response_hex': reply.hex(),
            'pending_notify_wires': [w.hex() for w in reward_wires],
        }
        presets_gm.replace_state(save, state)
    return 632, reply, 0


def pop_score_reward_notify(save, codec):
    """Consume pending 633 TakeExBossScoreRewardNotify wire payload after 631 -> 632."""
    with save.lock:
        state = deepcopy(save.reload())
        rt = state.get('exboss_runtime')
        if not isinstance(rt, dict):
            return None
        last = rt.get('last_end')
        if not isinstance(last, dict):
            return None
        wires = last.get('pending_notify_wires') or []
        if not wires:
            return None
        last['pending_notify_wires'] = []
        presets_gm.replace_state(save, state)
    body = b''.join(codec.field(1, bytes.fromhex(h)) for h in wires)
    return 633, body, None


def gm_describe(state: dict) -> dict:
    """Live ExBoss summary for GM describe()."""
    copy = deepcopy(state)
    rt, sched, status = _ensure_runtime(copy)
    if status != 'ok':
        projection = local_modes.exboss(copy)
        if projection:
            begin_ts = projection[0]['begin_time']
            current = [x['boss_id'] for x in projection[1]['boss_info']['boss_id_list']]
        else:
            begin_ts = 0
            current = []
        return {
            'available': False,
            'active': False,
            'settled': False,
            'entered': False,
            'begin': begin_ts,
            'bosses': current,
        }
    total_score = sum(int(rt['bosses'][str(r)].get('score', 0)) for r in rt['roots'])
    cfg = CONFIGS.get(rt['rank_id'])
    return {
        'available': True,
        'active': bool(rt.get('active')),
        'settled': False,
        'entered': int(rt.get('enter_times', 0)) > 0 or total_score > 0,
        'begin': int(rt['begin']),
        'bosses': [int(rt['bosses'][str(r)]['boss_id']) for r in rt['roots']],
        'roots': [int(r) for r in rt['roots']],
        'rank_id': int(rt['rank_id']),
        'enter_times': int(rt.get('enter_times', 0)),
        'max_times': int(cfg['challengeTimes']) if cfg else 4,
        'total_score': total_score,
    }


def gm_reset(state: dict, new_roots=None) -> None:
    """1.9-aligned current-period ExBoss cleanup (preserves claimed score rewards & receipts)."""
    rt, _, status = _ensure_runtime(state)
    if status != 'ok' or not isinstance(rt, dict):
        state.pop('exboss_runtime', None)
        _ensure_runtime(state)
        return
    roots = [int(r) for r in new_roots] if new_roots else list(rt['roots'])
    claimed = list(rt.get('claimed_score_rewards', []))
    reset_count = int(rt.get('gm_reset_count', 0)) + 1
    rt['roots'] = roots
    rt['bosses'] = {
        str(r): {'boss_id': int(r), 'score': 0, 'avatars': [], 'weapons': [], 'stigmata': [], 'last_avatars': []}
        for r in roots
    }
    rt['enter_times'] = 0
    rt['active'] = None
    rt['last_end'] = None
    rt['claimed_score_rewards'] = claimed
    rt['gm_reset_count'] = reset_count
