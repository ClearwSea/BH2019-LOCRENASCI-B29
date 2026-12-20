"""Dirac Sea / OpenworldEndless (endless_type=2) full 1-4F battle, scoring, reward & GM runtime."""
from copy import deepcopy
from functools import lru_cache
import hashlib
import json
from pathlib import Path
from random import Random
import time

from modules29 import endless as old_endless, abyss_rivals as rivals
from modules29 import sea_sim, sea_war

_FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'
CATALOG = json.loads((_FIXTURES / 'ow_endless_catalog.json').read_text(encoding='utf8'))
PLAYER_GROUPS = CATALOG['player_groups']
GROUPS_BY_LEVEL = {int(g['groupLevel']): g for g in CATALOG['groups']}
BATTLE_CONFIGS_BY_ID = {int(b['battleConfigID']): b for b in CATALOG['battle_configs']}
BATTLE_CONFIGS_BY_SCORE_ID = {}
for _bc in CATALOG['battle_configs']:
    BATTLE_CONFIGS_BY_SCORE_ID.setdefault(int(_bc['areaScoreConfigID']), []).append(_bc)
AREA_SCORE_CONFIGS = {int(k): v for k, v in CATALOG['area_score_configs'].items()}
MONSTER_GROUP_SCORES = {int(k): int(v) for k, v in CATALOG['monster_group_scores'].items()}
BATTLE_AREAS_BY_AREA_ID = {}
for _ba in CATALOG['battle_areas']:
    BATTLE_AREAS_BY_AREA_ID.setdefault(int(_ba['areaId']), []).append(_ba)
ITEMS_BY_ID = {int(k): v for k, v in CATALOG['items'].items()}
ITEM_EFFECTS_BY_TYPE = {int(k): v for k, v in CATALOG['item_effects'].items()}
INVADES_BY_HARD = {int(k): v for k, v in CATALOG['invades_by_hard'].items()}
BASE_REWARDS = CATALOG['base_rewards']
REWARDS = CATALOG['rewards']

_INFINITE_LEADERS = ('第二名别凹了？', '差一秒你不凹？', '没第一我睡不着啊！！')
_STARTER_ITEMS = {
    '150001': 2,
    '150004': 2,
    '150007': 2,
    '150020': 2,
    '150040': 2,
}


@lru_cache(maxsize=1)
def _bot_names() -> tuple[str, ...]:
    names = tuple(json.loads((_FIXTURES / 'endless-bot-names.json').read_bytes())['names'])
    if len(set(names)) < 19:
        raise ValueError('invalid Endless opponent name catalog')
    return names


def _replace_state(save, state):
    cur = save.reload()
    cur.clear()
    cur.update(state)
    save.commit()


def _seed(*parts) -> int:
    h = hashlib.sha256(':'.join(str(p) for p in parts).encode('utf8')).digest()
    return int.from_bytes(h[:8], 'big')


def _player_group_for_level(level: int):
    for row in PLAYER_GROUPS:
        if row['minPlayerLevel'] <= level <= row['maxPlayerLevel']:
            return row
    return None


def _default_group_for_level(level: int):
    pg = _player_group_for_level(level)
    if pg is None:
        return None
    choices = [g for g in CATALOG['groups'] if g['playerGroup'] == pg['playerGroup']]
    return min(choices, key=lambda r: r['groupLevel']) if choices else None


def _top_group_for_player_group(player_group: int):
    choices = [g for g in CATALOG['groups'] if g['playerGroup'] == player_group]
    return max(choices, key=lambda r: r['groupLevel']) if choices else None


def _default_battle_config(group: dict, begin: int) -> dict:
    scid = 1000 + int(group['groupHardLevel'])
    pool = BATTLE_CONFIGS_BY_SCORE_ID.get(scid) or CATALOG['battle_configs']
    idx = _seed('ow_bc', begin, group['groupLevel']) % len(pool)
    return pool[idx]


def _max_bracket_score(battle_config: dict, group: dict) -> int:
    sc = AREA_SCORE_CONFIGS.get(int(battle_config['areaScoreConfigID']))
    if not sc:
        return 30000
    total = 0
    for floor in sc['monsterFloors']:
        for gid in floor:
            total += MONSTER_GROUP_SCORES.get(int(gid), 0)
    for gid in sc['bossGroups']:
        total += MONSTER_GROUP_SCORES.get(int(gid), 0)
    return total + int(group.get('extraScore', 1000))


def _default_avatars_from_state(state: dict) -> list[dict]:
    owned = [a for a in state.get('avatars', []) if a.get('star', 0)]
    if not owned:
        return []
    assist_id = int(state.get('main', {}).get('assistant_avatar_id', 0))
    owned.sort(key=lambda a: (0 if int(a['id']) == assist_id else 1, -int(a.get('level', 1)), int(a['id'])))
    from modules29 import awake
    team = []
    for a in owned:
        if awake.PARTNER.get(a['id']) not in team:
            team.append(a['id'])
        if len(team) == 3:
            break
    return [_avatar_dict_from_save(state, aid) for aid in team]


def _avatar_dict_from_save(state: dict, avatar_id: int) -> dict:
    a = next((x for x in state.get('avatars', []) if int(x['id']) == avatar_id), None)
    if a is None:
        return {'avatar_id': avatar_id, 'star': 1, 'level': 1, 'weapon_id': 0, 'stigmata': [0, 0, 0]}
    weapons = {int(w['unique_id']): int(w['id']) for w in state.get('weapons', []) if isinstance(w, dict) and 'unique_id' in w}
    stigs = {int(s['unique_id']): int(s['id']) for s in state.get('stigmata', []) if isinstance(s, dict) and 'unique_id' in s}
    w_id = weapons.get(int(a.get('weapon_unique_id', 0)), 0)
    s1 = stigs.get(int(a.get('stigmata_unique_id_1', 0)), 0)
    s2 = stigs.get(int(a.get('stigmata_unique_id_2', 0)), 0)
    s3 = stigs.get(int(a.get('stigmata_unique_id_3', 0)), 0)
    return {
        'avatar_id': avatar_id,
        'star': int(a.get('star', 1)),
        'level': int(a.get('level', 1)),
        'weapon_id': w_id,
        'stigmata': [s1, s2, s3],
    }


def _encode_endless_avatar(av: dict, codec) -> bytes:
    stigs = av.get('stigmata', [0, 0, 0])
    out = (
        codec.field(1, int(av['avatar_id']))
        + codec.field(2, int(av.get('star', 1)))
        + codec.field(3, int(av.get('level', 1)))
    )
    if av.get('weapon_id'):
        out += codec.field(4, int(av['weapon_id']))
    for idx, tag in enumerate((5, 6, 7)):
        if idx < len(stigs) and int(stigs[idx]) > 0:
            out += codec.field(tag, int(stigs[idx]))
    return out


def _encode_item(item_id: int, num: int, codec) -> bytes:
    return codec.field(1, int(item_id)) + codec.field(2, int(num))


def _group_snapshot(rt, newly_finished=None, previous=0):
    """Project saved clears and partial progress into the JP progress list."""
    # The client caps unfinished encounters at 9999 (GetBattleProcess).
    done = dict.fromkeys(rt.get('finish_monster_group_list', []))
    rows = [{'group_id': gid, 'progress': 10000,
             'old_progress': previous if gid == newly_finished else 10000}
            for gid in done]
    rows.extend(row for row in rt.get('monster_group_progress', {}).values()
                if row['group_id'] not in done)
    return rows


def _encode_monster_group(row: dict, codec) -> bytes:
    return (
        codec.field(1, int(row['group_id']))
        + codec.field(2, int(row.get('progress', 0)))
        + codec.field(3, int(row.get('old_progress', 0)))
    )


def _encode_war_info(w: dict, codec) -> bytes:
    out = bytearray()
    for key, tag in (
        ('uid', 1), ('type', 2), ('item_id', 3), ('battle_id', 4),
        ('target_id', 5), ('from_who', 6), ('invasion_id', 7),
        ('score', 8), ('scene_gear', 9), ('time', 10),
    ):
        val = int(w.get(key, 0))
        if val or key in ('uid', 'type'):
            out.extend(codec.field(tag, val))
    return bytes(out)


def _temperature(rt: dict, group: dict) -> int:
    override = rt.get('hard_level_override')
    if isinstance(override, int) and 1 <= override <= 500:
        return override
    base = float(group.get('baseHardLevel', 30.0))
    # Lua already multiplies (score - 800) * HardLevel by 0.001.
    # The wire value is the displayed disturbance, not millidegrees.
    return max(1, int(round(base)))


def _ensure_runtime(state: dict, now: int | None = None):
    now = int(time.time()) if now is None else int(now)
    level = int(state['main']['level'])
    default_group = _default_group_for_level(level)
    if default_group is None:
        return None, None, now
    now = old_endless.season_time(state, now)
    begin, end = old_endless._period_window(now)
    rt = state.setdefault('ow_endless_runtime', {})
    if rt.get('begin') != begin or rt.get('end') != end:
        if rt.get('begin') and int(rt.get('max_score', 0)) > 0:
            prev_group = GROUPS_BY_LEVEL.get(int(rt.get('group', 0)))
            if prev_group is None:
                raise ValueError('invalid saved ow_endless group for previous reward')
            # Charge incoming attacks whose online-time deadline was reached
            # before logout, even when no further heartbeat ran before rollover.
            sea_war.settle(rt, state['uid'], rt, rt['end'])
            prev_gl = old_endless.settle_season(
                state, rt, prev_group, GROUPS_BY_LEVEL, default_group, 2, _ow_opponents)
        else:
            rt.pop('last_reward', None)
            prev_gl = int(rt.get('group', default_group['groupLevel']))
        prev_group = GROUPS_BY_LEVEL.get(prev_gl)
        if prev_group is None or prev_group['playerGroup'] != default_group['playerGroup']:
            prev_gl = int(default_group['groupLevel'])
        group = GROUPS_BY_LEVEL[prev_gl]
        bc = _default_battle_config(group, begin)
        rt.pop('stage_map', None)
        rt.pop('sea_area', None)
        rt.pop('sea_win', None)
        rt.pop('last_battle_end', None)
        rt.pop('pending_card', None)
        for key in ('sea_seq', 'sea_seconds', 'sea_supply', 'sea_next', 'sea_turn'):
            rt.pop(key, None)
        rt.pop('sea_bots', None)
        rt.pop('sea_key', None)
        rt['legacy_pace'] = False
        rt['begin'] = begin
        rt['end'] = end
        rt['group'] = prev_gl
        rt['battle_config_id'] = int(bc['battleConfigID'])
        rt['random_seed'] = (_seed('ow_seed', begin, prev_gl) & 0x7fffffff) or 1
        rt['score'] = 0
        rt['max_score'] = 0
        rt['score_time'] = begin
        rt['boss_extra_score'] = 0
        rt['reward_progress'] = 0
        rt['finish_monster_group_list'] = []
        rt['monster_group_progress'] = {}
        rt['effect_items'] = []
        rt['trap_add_items'] = []
        rt['traps_by_battle'] = {}
        rt['scene_gear_by_battle'] = {}
        rt['invasions'] = []
        rt['war_info_list'] = []
        rt.setdefault('next_unique_id', 1)
        rt['is_just_join'] = 1
        rt['active_battle'] = None
        rt['items'] = dict(_STARTER_ITEMS)
        if not rt.get('avatar_list'):
            rt['avatar_list'] = _default_avatars_from_state(state)
    group = GROUPS_BY_LEVEL.get(int(rt.get('group', default_group['groupLevel'])))
    if group is None:
        raise ValueError('invalid saved ow_endless group')
    activity = ('score', 'max_score', 'boss_extra_score', 'reward_progress',
                'finish_monster_group_list', 'monster_group_progress', 'effect_items',
                'trap_add_items', 'traps_by_battle', 'scene_gear_by_battle',
                'invasions', 'war_info_list', 'active_battle')
    if (group['playerGroup'] != default_group['playerGroup']
            and not any(rt.get(k) for k in activity)
            and rt.get('items', _STARTER_ITEMS) in (_STARTER_ITEMS, {**_STARTER_ITEMS, '150010': 1})):
        group = default_group
    rt['group'] = int(group['groupLevel'])
    # Ensure battle_config_id matches group's AreaScoreConfigID
    expected_scid = 1000 + int(group['groupHardLevel'])
    cur_bc = BATTLE_CONFIGS_BY_ID.get(int(rt.get('battle_config_id', 0)))
    if cur_bc is None or int(cur_bc['areaScoreConfigID']) != expected_scid:
        cur_bc = _default_battle_config(group, int(rt['begin']))
        rt['battle_config_id'] = int(cur_bc['battleConfigID'])
    if not rt.get('avatar_list'):
        rt['avatar_list'] = _default_avatars_from_state(state)
    rt.setdefault('legacy_pace', True)
    rt['world_time'] = now
    table = AREA_SCORE_CONFIGS[cur_bc['areaScoreConfigID']]
    sea_war.supply(rt, table['bossGroups'])
    sea_war.settle(rt, state['uid'], rt, now)
    return rt, group, now


def _ow_opponents(uid: int, rt: dict, group: dict, now: int):
    group_id = group['groupLevel']
    bc = BATTLE_CONFIGS_BY_ID.get(rt.get('battle_config_id'))
    if group_id != rt['group'] or not bc or bc['areaScoreConfigID'] != 1000 + group['groupHardLevel']:
        bc = _default_battle_config(group, rt['begin'])
        rt = dict(rt, group=group_id, battle_config_id=bc['battleConfigID'])
    names = Random(_seed(uid, rt['begin'], group_id, 'ow_names')).sample(_bot_names(), 19)
    if group_id == 35:
        names[:3] = _INFINITE_LEADERS
    bots = sea_sim.advance(rt, uid, group, AREA_SCORE_CONFIGS[bc['areaScoreConfigID']],
                           MONSTER_GROUP_SCORES, now)
    for name, bot in zip(names, bots):
        yield bot['uid'], name, bot['score'], bot['score_time']


def _bot_portraits(uid, begin, group_id):
    """Keep each simulated opponent's portrait across refreshes and restarts."""
    from modules29.presets_gm import ROWS
    suits = ROWS['AvatarData']
    # Independent of opponent names and sea_sim. Never change a save or
    # consume the RNG used for ranks, battles or invasion schedules.
    rng = Random(_seed(uid, begin, group_id, 'ow_portraits'))
    return {rivals.FIRST_BOT_UID + i: (aid, suits[aid]['unlockStar'])
            for i, aid in enumerate(rng.sample(sorted(suits), rivals.BOT_COUNT))}


def _encode_bots(uid: int, rt: dict, group: dict, now: int, player_level: int, codec, player_tag: int, brief_tag: int) -> bytes:
    portraits = _bot_portraits(uid, rt['begin'], group['groupLevel'])
    out = bytearray()
    for index, (bot_uid, name, score, stime) in enumerate(_ow_opponents(uid, rt, group, now)):
        bot = rt['sea_bots'][index] if group['groupLevel'] == rt['group'] else {}
        p = (
            codec.field(1, bot_uid)
            + codec.field(2, score)
            + codec.field(3, stime)
            + _invasion_wire(bot, codec)
            + codec.field(7, bot.get('max_score', score))
            + codec.field(8, 0)
        )
        aid, star = portraits[bot_uid]
        b = (
            codec.field(1, bot_uid)
            + codec.field(2, name)
            + codec.field(3, player_level)
            + codec.field(4, aid)
            + codec.field(5, star)
            + codec.field(7, player_level)
        )
        out.extend(codec.field(player_tag, p))
        out.extend(codec.field(brief_tag, b))
    return bytes(out)


def _invasion_wire(rt, codec):
    out = bytearray()
    for inv in rt.get('invasions', []):
        inv_b = (
            codec.field(1, int(inv['id']))
            + codec.field(2, int(inv.get('invader_id', 0)))
            + codec.field(3, int(inv.get('active_time', 0)))
            + b''.join(codec.field(4, int(bid)) for bid in inv.get('buff_list', []))
            + codec.field(5, int(inv.get('sub_score', 0)))
            + codec.field(6, int(inv.get('battle_id', 0)))
            + codec.field(7, int(inv.get('invasion_id', 0)))
        )
        out.extend(codec.field(4, inv_b))
    return bytes(out)


def _encode_self_player(state: dict, rt: dict, codec) -> bytes:
    uid = int(state['uid'])
    out = bytearray(
        codec.field(1, uid)
        + codec.field(2, int(rt.get('score', 0)))
        + codec.field(3, int(rt.get('score_time', rt.get('begin', 0))))
    )
    out.extend(_invasion_wire(rt, codec))
    for av in rt.get('avatar_list', []):
        out.extend(codec.field(5, _encode_endless_avatar(av, codec)))
    for ef in rt.get('effect_items', []):
        out.extend(codec.field(6, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    out.extend(codec.field(7, int(rt.get('max_score', rt.get('score', 0)))))
    out.extend(codec.field(8, int(rt.get('reward_progress', 0))))
    return bytes(out)


def status_entry(state: dict, codec, now: int | None = None) -> bytes | None:
    """Build EndlessStatus entry for endless_type=2 (Dirac Sea)."""
    rt, group, _ = _ensure_runtime(state, now)
    if rt is None or group is None:
        return None
    out = bytearray(
        codec.field(1, 2)
        + codec.field(2, int(rt['begin']))
        + codec.field(3, int(rt['end']))
        + codec.field(4, int(rt['end']))
        + codec.field(5, 0)
        + codec.field(6, int(rt.get('score', 0)))
        + codec.field(7, int(rt['group']))
    )
    for av in rt.get('avatar_list', []):
        out.extend(codec.field(8, _encode_endless_avatar(av, codec)))
    out.extend(codec.field(9, 1))
    return bytes(out)


def data(save, body, codec, catalog):
    """GetOpenworldEndlessDataReq (1251) -> GetOpenworldEndlessDataRsp (1252)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None or group is None:
            return 1252, codec.field(1, 2), 2  # LEVEL_LACK
        just_join = int(rt.get('is_just_join', 0))
        rt['is_just_join'] = 0
        bots = _encode_bots(int(state['uid']), rt, group, now, int(state['main']['level']), codec, 8, 9)
        _replace_state(save, state)
    return _ranking_packet(state, rt, group, bots, just_join, codec)


def _ranking_packet(state, rt, group, bots, just_join, codec):
    top = _top_group_for_player_group(int(group['playerGroup'])) or group
    top_id = int(top['groupLevel'])
    top_count = 20 if top_id == int(rt['group']) else 19
    inv_cfg = INVADES_BY_HARD.get(int(group['groupHardLevel']), {})
    inv_id = int(inv_cfg.get('invadeID', 1))
    temp = _temperature(rt, group)

    payload = bytearray(
        codec.field(1, 0)
        + codec.field(3, int(group['playerGroup']))
        + codec.field(4, int(rt['group']))
        + codec.field(5, int(rt['begin']))
        + codec.field(6, int(rt['end']))
        + codec.field(7, int(rt['end']))
        + codec.field(8, _encode_self_player(state, rt, codec))
        + codec.field(9, old_endless._encode_self_brief(state, codec))
        + bots
        + codec.field(10, int(rt['random_seed']))
    )
    for iid, num in sorted(rt.get('items', {}).items()):
        if int(num) > 0:
            payload.extend(codec.field(11, _encode_item(int(iid), int(num), codec)))
    for gid in rt.get('finish_monster_group_list', []):
        payload.extend(codec.field(12, int(gid)))
    payload.extend(codec.field(13, int(rt['battle_config_id'])))
    for ef in rt.get('effect_items', []):
        payload.extend(codec.field(14, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    for ta in rt.get('trap_add_items', []):
        payload.extend(codec.field(15, _encode_item(ta['item_id'], ta.get('num', 1), codec)))
    payload.extend(codec.field(16, int(rt.get('boss_extra_score', 0))))
    payload.extend(codec.field(17, just_join))
    payload.extend(codec.field(18, top_id))
    payload.extend(codec.field(19, top_count))
    payload.extend(codec.field(20, 0))
    payload.extend(codec.field(21, inv_id))
    payload.extend(codec.field(22, temp))
    for w in rt.get('war_info_list', [])[-20:]:
        payload.extend(codec.field(23, _encode_war_info(w, codec)))
    for mg in _group_snapshot(rt):
        payload.extend(codec.field(26, _encode_monster_group(mg, codec)))
    return 1252, bytes(payload), 0


def _areas(rt):
    cfg = BATTLE_CONFIGS_BY_ID[rt['battle_config_id']]
    return cfg['areaIDList'] + cfg['bossAreaIDList']


def _battle_areas(rt):
    return {row['battleID']: row for area in _areas(rt)
            for row in BATTLE_AREAS_BY_AREA_ID[area]}


def _route(rt):
    cfg = BATTLE_CONFIGS_BY_ID[rt['battle_config_id']]
    return sea_sim.route(AREA_SCORE_CONFIGS[cfg['areaScoreConfigID']])


def stage_inner_data(save, body, codec, catalog):
    """GetOpenworldEndlessStageInnerDataReq (1258) -> GetOpenworldEndlessStageInnerDataRsp (1259)."""
    req = codec.decode(body)
    area_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, _ = _ensure_runtime(state)
        if rt is None or area_id not in _areas(rt):
            return 1259, codec.field(1, 1), 1
        active = rt.get('active_battle') or {}
        if active and _battle_areas(rt).get(active['battle_id'], {}).get('areaId') != area_id:
            return 1259, codec.field(1, 1), 1
        if rt.get('sea_area') != area_id:
            rt.pop('pending_card', None)
        rt['sea_area'] = area_id
        _replace_state(save, state)
    battles = BATTLE_AREAS_BY_AREA_ID.get(area_id, [])
    payload = bytearray(codec.field(1, 0))
    traps_map = rt.get('traps_by_battle', {})
    gear_map = rt.get('scene_gear_by_battle', {})
    for ba in battles:
        bid = int(ba['battleID'])
        b_out = bytearray(codec.field(1, bid))
        for tr in traps_map.get(str(bid), []):
            tr_b = (
                codec.field(1, int(tr['item_id']))
                + codec.field(2, bid)
                + codec.field(3, int(tr['unique_id']))
                + codec.field(4, int(tr.get('set_uid', 0)))
            )
            b_out.extend(codec.field(2, tr_b))
        gear = int(gear_map.get(str(bid), 0))
        if gear:
            b_out.extend(codec.field(3, gear))
        payload.extend(codec.field(2, bytes(b_out)))
    for ef in rt.get('effect_items', []):
        payload.extend(codec.field(3, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    return 1259, bytes(payload), 0


def battle_begin(save, body, codec, catalog):
    """OpenworldEndlessBattleBeginReq (1270) -> OpenworldEndlessBattleBeginRsp (1271)."""
    from modules29 import dispatch_jobs
    req = codec.decode(body)
    battle_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    monster_group_id = int(req.get(3, [0])[0]) if 3 in req and req[3] else 0
    layer_number = int(req.get(4, [0])[0]) if 4 in req and req[4] else 0
    tx = req[5][0].decode('utf8', errors='replace') if 5 in req and req[5] and isinstance(req[5][0], bytes) else ''
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None:
            return 1271, codec.field(1, 1), 1
        battle = _battle_areas(rt).get(battle_id)
        team = [a["avatar_id"] for a in rt["avatar_list"]]
        if (not battle or req.get(1) != [battle_id] or len(team) > 3 or not dispatch_jobs.team(state, team)
                or (monster_group_id and monster_group_id not in _route(rt))
                or (rt.get('sea_area') and rt['sea_area'] != battle['areaId'])):
            return 1271, codec.field(1, 1), 1
        start = {
            'battle_id': battle_id,
            'monster_group_id': monster_group_id,
            'layer_number': layer_number,
            'transaction_str': tx,
        }
        active = rt.get('active_battle')
        if active:
            if any(active.get(k) != v for k, v in start.items()):
                return 1271, codec.field(1, 1), 1
            return 1271, codec.field(1, 0), 0
        rt['active_battle'] = dict(start, begin_time=now, avatar_ids=team)
        _replace_state(save, state)
    return 1271, codec.field(1, 0), 0


def battle_end(save, body, codec, catalog):
    """OpenworldEndlessBattleEndReq (1272) -> OpenworldEndlessBattleEndRsp (1273)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1273, codec.field(1, 1), 1
        req = codec.decode(body)
        active = rt.get('active_battle') or {}
        bid = req.get(1, [0])[0]
        tx = req.get(11, [b''])[0]
        receipt = hashlib.sha256(body).hexdigest()
        if not active and rt.get('last_battle_end', {}).get('receipt') == receipt:
            return 1273, codec.field(1, 0), 0
        if (not bid or req.get(1) != [active.get('battle_id')]
                or req.get(11, [b'']) != [active.get('transaction_str', '').encode('utf8')]
                or len(req.get(6, ())) != 1 or req[6][0] not in (1, 2, 3, 4)
                or (active.get('monster_group_id') and req.get(8, [0])[0] not in (0, active['monster_group_id']))):
            return 1273, codec.field(1, 1), 1
        cleared = active.get('cleared_items')
        if cleared is None:
            cleared = _clear_single_battle_buffs(rt)
        if req.get(6) == [1] and tx:
            for event in rt['invasions']:
                if event.get('battle_id') == bid and not event.get('win_tx'):
                    event.update(win_tx=active['transaction_str'], cleared_items=cleared)
        rt['last_battle_end'] = dict(active, receipt=receipt, won=req[6] == [1], cleared_items=cleared)
        rt['active_battle'] = None
        rt.pop('pending_card', None)
        _replace_state(save, state)
    return 1273, codec.field(1, 0), 0


def _clear_single_battle_buffs(rt: dict) -> list[dict]:
    cleared = []
    kept = []
    for ef in rt.get('effect_items', []):
        item_cfg = ITEMS_BY_ID.get(int(ef['item_id']), {})
        eff_cfg = ITEM_EFFECTS_BY_TYPE.get(int(item_cfg.get('type', 0)), {})
        if int(eff_cfg.get('clearType', 1)) == 1 or ef['item_id'] == 150040:
            cleared.append(ef)
        else:
            kept.append(ef)
    rt['effect_items'] = kept
    return cleared


def finish_monster_group(save, body, codec, catalog):
    """FinishOpenworldEndlessMonsterGroupReq (1256) -> FinishOpenworldEndlessMonsterGroupRsp (1257)."""
    from modules29 import dispatch_jobs
    req = codec.decode(body)
    group_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    extra_score = int(req.get(3, [0])[0]) if 3 in req and req[3] else 0
    battle_id = int(req.get(4, [0])[0]) if 4 in req and req[4] else 0
    tx = req[8][0].decode('utf8', errors='replace') if 8 in req and req[8] and isinstance(req[8][0], bytes) else ''
    req_avatars = []
    for raw_av in req.get(2, []):
        av = codec.decode(raw_av).get(1, []) if isinstance(raw_av, bytes) else []
        if len(av) != 1 or type(av[0]) is not int or not av[0]:
            return 1257, codec.field(1, 1), 1
        req_avatars.append(av[0])

    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None or group is None:
            return 1257, codec.field(1, 1), 1
        bc = BATTLE_CONFIGS_BY_ID.get(int(rt['battle_config_id'])) or _default_battle_config(group, int(rt['begin']))
        sc = AREA_SCORE_CONFIGS.get(int(bc['areaScoreConfigID']), {})
        boss_groups = [int(x) for x in sc.get('bossGroups', [])]
        is_boss = group_id in boss_groups
        base_pts = MONSTER_GROUP_SCORES.get(group_id, 0)
        old_score = int(rt.get('score', 0))
        finished = rt.setdefault('finish_monster_group_list', [])
        if group_id not in sea_sim.route(sc):
            return 1257, codec.field(1, 1), 1
        active = rt.get('active_battle') or {}
        # Group-only reports exist in older saves. A transaction may arrive
        # on either side of 1272, but only for that particular won encounter.
        encounter = active
        if not active and (battle_id or tx):
            encounter = rt.get('last_battle_end', {})
            if not encounter.get('won') or not tx or encounter.get('monster_group_id') != group_id:
                return 1257, codec.field(1, 1), 1
        if encounter and (battle_id != encounter.get('battle_id') or tx != encounter.get('transaction_str', '')
                          or encounter.get('monster_group_id', 0) not in (0, group_id)):
            return 1257, codec.field(1, 1), 1
        if req_avatars and (len(req_avatars) > 3 or not dispatch_jobs.team(state, req_avatars)
                            or encounter.get('avatar_ids') and set(req_avatars) != set(encounter['avatar_ids'])):
            return 1257, codec.field(1, 1), 1
        bonus = min(extra_score, group['extraScore']) if is_boss else 0
        if encounter:
            if encounter.get('credited_group', group_id) != group_id:
                return 1257, codec.field(1, 1), 1
            encounter['credited_group'] = group_id
            bonus = encounter.setdefault('credited_bonus', bonus)
        first_clear, delta = sea_sim.credit(rt, group_id, base_pts, bonus)
        if is_boss and first_clear:
            from modules29 import story_missions
            story_missions.record_event(state, 350, amount=5)
            sea_war.supply(rt, boss_groups)
        rt['score'] = old_score + delta
        rt['max_score'] = max(int(rt.get('max_score', 0)), int(rt['score']))
        if rt['score'] != old_score:
            rt['score_time'] = now
        partial = rt.setdefault('monster_group_progress', {}).pop(str(group_id), {})
        if req_avatars and (active or not encounter):
            rt['avatar_list'] = [_avatar_dict_from_save(state, aid) for aid in req_avatars]
        cleared = encounter.get('cleared_items')
        if cleared is None:
            cleared = _clear_single_battle_buffs(rt) if active or first_clear or delta else []
            if active:
                active['cleared_items'] = cleared
        new_score = int(rt['score'])
        rem_mg = _group_snapshot(rt, group_id if first_clear else None, partial.get('progress', 0))
        fin_copy = list(finished)
        _replace_state(save, state)

    payload = bytearray(codec.field(1, 0))
    for gid in fin_copy:
        payload.extend(codec.field(2, int(gid)))
    payload.extend(codec.field(3, group_id))
    for ef in cleared:
        payload.extend(codec.field(4, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    payload.extend(codec.field(5, new_score))
    payload.extend(codec.field(6, battle_id))
    payload.extend(codec.field(7, old_score))
    payload.extend(codec.field(8, 1 if is_boss else 0))
    if tx:
        payload.extend(codec.field(9, tx))
    for mg in rem_mg:
        payload.extend(codec.field(10, _encode_monster_group(mg, codec)))
    return 1257, bytes(payload), 0


def set_monster_group_progress(save, body, codec, catalog):
    """SetOpenworldEndlessMonsterGroupProgressReq (1280) -> Rsp (1281)."""
    req = codec.decode(body)
    group_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    progress = int(req.get(2, [0])[0]) if 2 in req and req[2] else 0
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1281, codec.field(1, 1), 1
        if group_id not in _route(rt):
            return 1281, codec.field(1, 2), 2  # GROUP_ERROR
        if group_id in rt.get('finish_monster_group_list', []):
            return 1281, codec.field(1, 4), 4  # HAS_FINISHED
        if not 0 <= progress < 10000:
            return 1281, codec.field(1, 2), 2
        prog_map = rt.setdefault('monster_group_progress', {})
        prev = int(prog_map.get(str(group_id), {}).get('progress', 0))
        if progress < prev:
            return 1281, codec.field(1, 2), 2
        prog_map[str(group_id)] = {
            'group_id': group_id,
            'progress': progress,
            'old_progress': prev,
        }
        rem_mg = _group_snapshot(rt)
        _replace_state(save, state)
    payload = bytearray(codec.field(1, 0))
    for mg in rem_mg:
        payload.extend(codec.field(2, _encode_monster_group(mg, codec)))
    return 1281, bytes(payload), 0


def change_avatar(save, body, codec, catalog):
    """OpenworldEndlessChangeAvatarReq (1282) -> OpenworldEndlessChangeAvatarRsp (1283)."""
    from modules29 import dispatch_jobs
    req = codec.decode(body)
    team = codec.numeric_list(req, 1)
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1283, codec.field(1, 1), 1
        if rt.get('active_battle') or not 1 <= len(team) <= 3 or not dispatch_jobs.team(state, team):
            return 1283, codec.field(1, 2), 2  # AVATAR_ERROR
        rt['avatar_list'] = [_avatar_dict_from_save(state, aid) for aid in team]
        _replace_state(save, state)
    return 1283, codec.field(1, 0), 0


def use_item(save, body, codec, catalog):
    """UseOpenworldEndlessItemReq (1254) -> UseOpenworldEndlessItemRsp (1255)."""
    req = codec.decode(body)
    item_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    target_uid = int(req.get(2, [0])[0]) if 2 in req and req[2] else 0
    item_num = int(req.get(4, [1])[0]) if 4 in req and req[4] else 1
    if (req.get(1) != [item_id] or req.get(4, [1]) != [1]
            or item_id not in ITEMS_BY_ID):
        return 1255, codec.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None:
            return 1255, codec.field(1, 10), 10  # NOT_JOIN
        if (ITEMS_BY_ID[item_id]['type'] == 3
                and state.get('endless_runtime', {}).get('interaction_mode') == 'peace'):
            return 1255, codec.field(1, 9), 9
        if item_id == sea_war.ITEM:
            return _send_invasion(save, state, rt, now, req, target_uid, item_num, codec, catalog)
        items = rt.setdefault('items', {})
        have = int(items.get(str(item_id), 0))
        if have < item_num:
            return 1255, codec.field(1, 2), 2  # ITEM_LACK
        itype = ITEMS_BY_ID[item_id]['type']
        battle_id = int((rt.get('active_battle') or {}).get('battle_id', 0))
        effects = rt.setdefault('effect_items', [])
        if itype == 2 or item_id == 150040:
            if any(e['item_id'] == item_id for e in effects):
                return 1255, codec.field(1, 1), 1
            if item_id == 150040:
                effects[:] = [e for e in effects if ITEMS_BY_ID.get(e['item_id'], {}).get('type') != 6]
            effects.append({'item_id': item_id, 'num': 1})
        elif itype == 3:
            traps = rt.setdefault('traps_by_battle', {}).setdefault(str(battle_id), [])
            limit = _battle_areas(rt).get(battle_id, {}).get('trapMaxNum', 0)
            if len(traps) >= limit:
                return 1255, codec.field(1, 1), 1
            uid_trap = int(rt.get('next_unique_id', 1))
            rt['next_unique_id'] = uid_trap + 1
            traps.append({
                'item_id': item_id,
                'unique_id': uid_trap,
                'set_uid': int(state['uid']),
            })
        elif item_id == 150020:
            # 1254 does not contain the switch. Charge only on a changed
            # scene gear report (1266), never on a cancelled or repeated use.
            rt['pending_card'] = battle_id
        else:
            return 1255, codec.field(1, 1), 1
        if item_id != 150020:
            items[str(item_id)] = have - 1  # Keep the zero for 1253.
        eff_copy = list(effects)
        _replace_state(save, state)

    payload = bytearray(
        codec.field(1, 0)
        + codec.field(2, 0)
        + codec.field(3, item_id)
        + codec.field(4, battle_id)
    )
    for ef in eff_copy:
        payload.extend(codec.field(5, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    payload.extend(codec.field(7, target_uid))
    return 1255, bytes(payload), 0


def trigger_trap(save, body, codec, catalog):
    """TriggerOpenworldEndlessTrapReq (1260) -> TriggerOpenworldEndlessTrapRsp (1261)."""
    req = codec.decode(body)
    unique_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    item_id = int(req.get(2, [0])[0]) if 2 in req and req[2] else 0
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1261, codec.field(1, 2), 2  # NOT_JOIN
        item_cfg = ITEMS_BY_ID.get(item_id, {})
        relate_buff = int(item_cfg.get('relateBuff', 0))
        hits = [(int(bid), rows, t) for bid, rows in rt.get('traps_by_battle', {}).items()
                for t in rows if t.get('unique_id') == unique_id]
        if (not unique_id or len(hits) != 1 or item_cfg.get('type') != 3 or not relate_buff
                or req.get(1) != [unique_id] or req.get(2) != [hits[0][2]['item_id']]):
            return 1261, codec.field(1, 1), 1
        bid, rows, trap = hits[0]
        if not _in_scene(rt, bid):
            return 1261, codec.field(1, 1), 1
        rows.remove(trap)
        if not any(e['item_id'] == 150040 for e in rt.get('effect_items', [])):
            effs = [e for e in rt.get('effect_items', []) if int(e['item_id']) != relate_buff]
            effs.append({'item_id': relate_buff, 'num': 1})
            rt['effect_items'] = effs
        _replace_state(save, state)
    return 1261, codec.field(1, 0), 0


def finish_invasion_monster(save, body, codec, catalog):
    """FinishOpenworldEndlessInvasionMonsterReq (1262) -> Rsp (1263)."""
    req = codec.decode(body)
    inv_id = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    battle_id = int(req.get(2, [0])[0]) if 2 in req and req[2] else 0
    tx = req[3][0].decode('utf8', errors='replace') if 3 in req and req[3] and isinstance(req[3][0], bytes) else ''
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1263, codec.field(1, 3), 3  # NOT_JOIN
        inv = next((v for v in rt['invasions'] if v['id'] == inv_id), None)
        if not inv or not battle_id or inv.get('battle_id') != battle_id:
            return 1263, codec.field(1, 4), 4
        # The native client completes 1272 before 1262, with the same transaction.
        legacy_win = rt.get('sea_win') == [inv_id, battle_id, tx]
        if not tx or (inv.get('win_tx') != tx and not legacy_win):
            return 1263, codec.field(1, 1), 1
        if legacy_win:
            rt.pop('sea_win')
        sub_score = sea_war.clear(rt, state['uid'], rt, inv, rt['world_time'])
        # A delayed 1262 must not consume the next encounter's items.
        cleared = inv.get('cleared_items', [])
        score = int(rt.get('score', 0))
        _replace_state(save, state)
    payload = bytearray(
        codec.field(1, 0)
        + codec.field(2, sub_score)
        + codec.field(3, inv_id)
    )
    for ef in cleared:
        payload.extend(codec.field(4, _encode_item(ef['item_id'], ef.get('num', 1), codec)))
    payload.extend(codec.field(5, score))
    payload.extend(codec.field(6, battle_id))
    if tx:
        payload.extend(codec.field(7, tx))
    return 1263, bytes(payload), 0


def _in_scene(rt, bid):
    area = _battle_areas(rt).get(bid)
    current = (rt.get('active_battle') or {}).get('battle_id')
    return (area and (not current or current == bid)
            and (not rt.get('sea_area') or rt['sea_area'] == area['areaId']))


def report_data(save, body, codec, catalog):
    """ReportOpenworldEndlessDataReq (1266) -> ReportOpenworldEndlessDataRsp (1267)."""
    req = codec.decode(body)
    rtype = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1267, codec.field(1, 1), 1
        if rtype == 1:
            raw = req.get(2, [None])[0]
            report = codec.decode(raw) if isinstance(raw, bytes) else {}
            event = next((v for v in rt['invasions'] if v['id'] == report.get(1, [0])[0]), None)
            bid = report.get(2, [0])[0]
            bc = BATTLE_CONFIGS_BY_ID[rt['battle_config_id']]
            if (not event or not bid or event.get('battle_id') not in (None, 0, bid)
                    or not any(ba['battleID'] == bid for area in bc['areaIDList']
                               for ba in BATTLE_AREAS_BY_AREA_ID[area])
                    or any(v != event and v.get('battle_id') == bid for v in rt['invasions'])):
                return 1267, codec.field(1, 1), 1
            event['battle_id'] = bid
        elif rtype == 2 and 3 in req and req[3] and isinstance(req[3][0], bytes):
            bd = codec.decode(req[3][0])
            bid = int(bd.get(1, [0])[0]) if 1 in bd and bd[1] else 0
            gear = int(bd.get(2, [0])[0]) if 2 in bd and bd[2] else 0
            if (bd.get(1) != [bid] or bd.get(2) != [gear] or not _in_scene(rt, bid)
                    or not 0 <= gear <= 0xffffffff):
                return 1267, codec.field(1, 1), 1
            gears = rt.setdefault('scene_gear_by_battle', {})
            if gears.get(str(bid), 0) != gear:
                if rt.get('pending_card') not in (0, bid) or rt['items'].get('150020', 0) < 1:
                    return 1267, codec.field(1, 1), 1
                rt['items']['150020'] -= 1
                rt.pop('pending_card')
                gears[str(bid)] = gear
        else:
            return 1267, codec.field(1, 1), 1
        _replace_state(save, state)
    return 1267, codec.field(1, 0), 0


def player_war_info(save, body, codec, catalog):
    """GetOpenworldEndlessPlayerWarInfoReq (1275) -> Rsp (1276)."""
    req = codec.decode(body)
    target_uid = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1276, codec.field(1, 1), 1
    war_list = [
        w for w in rt.get('war_info_list', [])
        if target_uid in (0, int(w.get('uid', 0)), int(w.get('target_id', 0)))
    ]
    payload = bytearray(codec.field(1, 0) + codec.field(2, target_uid))
    for w in war_list[-20:]:
        payload.extend(codec.field(3, _encode_war_info(w, codec)))
    return 1276, bytes(payload), 0


def top_group(save, body, codec, catalog):
    """GetOpenworldEndlessTopGroupReq (1278) -> GetOpenworldEndlessTopGroupRsp (1279)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None or group is None:
            return 1279, codec.field(1, 2), 2  # TOP_GROUP_NOT_OPEN
    top = _top_group_for_player_group(int(group['playerGroup'])) or group
    temp = _temperature(rt, top)
    payload = (
        codec.field(1, 0)
        + _encode_bots(int(state['uid']), rt, top, now, int(state['main']['level']), codec, 2, 3)
        + codec.field(5, temp)
    )
    return 1279, payload, 0


def take_base_reward(save, body, codec, catalog):
    """TakeEndlessBaseRewardReq (1201, type=2) -> TakeEndlessBaseRewardRsp (1202)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1202, codec.field(1, 3), 3  # NOT_JOIN
        group_lv = int(rt['group'])
        max_score = int(rt.get('max_score', rt.get('score', 0)))
        claimed = int(rt.get('reward_progress', 0))
        eligible = sorted(
            (r for r in BASE_REWARDS if r['groupLevel'] == group_lv and claimed < r['minScore'] <= max_score),
            key=lambda r: r['minScore'],
        )
        granted_ids = []
        reward_blobs = []
        for row in eligible:
            rid = int(row['rewardID'])
            rdef = REWARDS.get(str(rid))
            if rdef is None:
                return 1202, codec.field(1, 1), 1
            try:
                rb = old_endless._grant_catalog_reward(state, rdef, catalog, codec)
            except ValueError:
                return 1202, codec.field(1, 1), 1
            reward_blobs.append(codec.field(3, rb))
            granted_ids.append(rid)
            claimed = int(row['minScore'])
        rt['reward_progress'] = claimed
        _replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, claimed)
        + b''.join(reward_blobs)
        + b''.join(codec.field(4, rid) for rid in granted_ids)
        + codec.field(5, 2)
    )
    return 1202, payload, 0


def gm_describe(state: dict) -> dict:
    """Return live Dirac Sea state for GM panel."""
    snap = deepcopy(state)
    rt, group, _ = _ensure_runtime(snap)
    if rt is None or group is None:
        return {'available': False}
    pg = int(group['playerGroup'])
    eligible_pg = int(_default_group_for_level(int(snap['main']['level']))['playerGroup'])
    tier_choices = [
        {'group_level': int(g['groupLevel']), 'hard_level': int(g['groupHardLevel']), 'base_temp': int(round(g['baseHardLevel']))}
        for g in sorted((x for x in CATALOG['groups'] if x['playerGroup'] == eligible_pg), key=lambda r: r['groupLevel'])
    ]
    bc = BATTLE_CONFIGS_BY_ID.get(int(rt['battle_config_id']), {})
    scid = 1000 + int(group['groupHardLevel'])
    bc_choices = [int(b['battleConfigID']) for b in BATTLE_CONFIGS_BY_SCORE_ID.get(scid, [])[:12]]
    return {
        'available': True,
        'reward_progress': int(rt.get('reward_progress', 0)),
        'select_type': int(snap.get('endless_runtime', {}).get('select_type', 1)),
        'group_level': int(rt['group']),
        'player_group': pg,
        'score': int(rt.get('score', 0)),
        'max_score': int(rt.get('max_score', 0)),
        'boss_extra_score': int(rt.get('boss_extra_score', 0)),
        'cleared_groups': len(rt.get('finish_monster_group_list', [])),
        'battle_config_id': int(rt['battle_config_id']),
        'environments': bc.get('environmentIDList', []),
        'temperature': _temperature(rt, group),
        'temperature_override': rt.get('hard_level_override'),
        'begin': int(rt['begin']),
        'end': int(rt['end']),
        'tiers': tier_choices,
        'battle_config_choices': bc_choices,
    }


def gm_apply(state: dict, option: str, value) -> None:
    """Mutate live Dirac Sea runtime state from GM."""
    rt, group, _ = _ensure_runtime(state)
    if rt is None or group is None:
        raise ValueError('ow_endless unavailable for captain level')
    if option in ('ow_endless_group', 'ow_endless_battle_config', 'ow_endless_reset'):
        shared = state.get('endless_runtime', {})
        if (rt.get('active_battle') or (rt.get('stage_map') or {}).get('active_stage')
                or shared.get('begin') == rt['begin'] and shared.get('active')):
            raise ValueError('请先退出深渊战斗')
    if option == 'endless_select_type':
        if type(value) is not int or value not in (1, 2):
            raise ValueError('invalid endless select_type')
        old_rt, _, _ = old_endless._ensure_runtime(state)
        if old_rt is not None:
            old_rt['select_type'] = int(value)
            old_rt['reserved_mode'] = int(value)
    elif option == 'ow_endless_temperature':
        if value is None:
            rt.pop('hard_level_override', None)
        else:
            if type(value) is not int or not 1 <= value <= 500:
                raise ValueError('invalid temperature')
            rt['hard_level_override'] = value
    elif option == 'ow_endless_group':
        if (type(value) is not int or value not in GROUPS_BY_LEVEL
                or GROUPS_BY_LEVEL[value]['playerGroup'] != _default_group_for_level(int(state['main']['level']))['playerGroup']):
            raise ValueError('invalid ow_endless group')
        if value != rt['group'] and (rt['invasions'] or any(b.get('invasions') for b in rt.get('sea_bots', ()))):
            raise ValueError('unresolved interference')
        if value == rt['group']:
            return
        rt['group'] = value
        new_group = GROUPS_BY_LEVEL[value]
        bc = _default_battle_config(new_group, int(rt['begin']))
        rt['battle_config_id'] = int(bc['battleConfigID'])
    elif option == 'ow_endless_battle_config':
        if type(value) is not int or value not in BATTLE_CONFIGS_BY_ID:
            raise ValueError('invalid battle_config_id')
        if value != rt['battle_config_id'] and (rt['invasions'] or any(b.get('invasions') for b in rt.get('sea_bots', ()))):
            raise ValueError('unresolved interference')
        rt['battle_config_id'] = value
    elif option == 'ow_endless_reset':
        rt['score'] = 0
        rt['max_score'] = 0
        rt['boss_extra_score'] = 0
        rt['reward_progress'] = 0
        rt['finish_monster_group_list'] = []
        rt['monster_group_progress'] = {}
        rt['effect_items'] = []
        rt['traps_by_battle'] = {}
        rt['scene_gear_by_battle'] = {}
        rt['invasions'] = []
        rt['active_battle'] = None
        rt.pop('stage_map', None)
        rt.pop('sea_area', None)
        rt['trap_add_items'] = []
        rt.pop('sea_win', None)
        rt.pop('last_battle_end', None)
        rt.pop('pending_card', None)
        rt.pop('sea_supply', None)
        rt['items'] = dict(_STARTER_ITEMS)
    else:
        raise ValueError('unsupported ow_endless option')


def _send_invasion(save, state, rt, now, req, target, count, codec, catalog):
    from modules29 import dispatch_jobs
    group = GROUPS_BY_LEVEL[rt['group']]
    cfg = INVADES_BY_HARD[group['groupHardLevel']]
    raw = req.get(3, [None])[0]
    selection = codec.decode(raw) if isinstance(raw, bytes) else {}
    team = codec.numeric_list(selection, 2)
    supplied = codec.numeric_list(selection, 3)
    shared = state.get('endless_runtime', {})
    if shared.get('interaction_mode') == 'peace':
        return 1255, codec.field(1, 9), 9
    if count != 1 or shared.get('current_mode') != 2 or shared.get('begin') != rt['begin']:
        return 1255, codec.field(1, 9), 9
    if selection.get(1) != [cfg['invadeID']]:
        return 1255, codec.field(1, 8), 8
    if len(team) > cfg['avatarMaxNum'] or not dispatch_jobs.team(state, team):
        return 1255, codec.field(1, 3), 3
    if catalog is None:
        catalog = {'growth': json.loads((_FIXTURES / 'growth_catalog.json').read_bytes())}
    buffs = sea_war.team_buffs(cfg['invadeID'], team, state['avatars'], catalog)
    if supplied and sorted(supplied) != sorted(buffs):
        return 1255, codec.field(1, 3), 3
    uid = state['uid']
    list(_ow_opponents(uid, rt, group, now))
    rc, eid = sea_war.launch(rt, uid, uid, target, now, cfg, ITEMS_BY_ID[sea_war.ITEM]['paramTime'], buffs)
    if rc:
        return 1255, codec.field(1, rc), rc
    _replace_state(save, state)
    return 1255, (codec.field(1, 0) + codec.field(2, eid) + codec.field(3, sea_war.ITEM)
                  + codec.field(7, target) + codec.field(8, len(buffs))), 0


def heartbeat(save, state, shared, session, now):
    sea = state.get('ow_endless_runtime', {})
    if not sea.get('max_score') or sea.get('begin') != shared.get('begin'):
        return
    before = shared.get('interaction_time', 0)
    if not rivals.sample(shared, session, now):
        return
    elapsed = shared.get('interaction_time', 0) - before
    # Keep the shared exposure budget moving without ticking inactive tower fuses.
    for bomb in shared.get('bombs', ()):
        bomb['deadline'] += elapsed
    sea['sea_seconds'] = sea.get('sea_seconds', 0) + elapsed
    rt, group, now = _ensure_runtime(state, now)
    if not rt:
        return
    list(_ow_opponents(state['uid'], rt, group, now))
    if elapsed:
        sea_war.act(rt, shared, state['uid'], now, INVADES_BY_HARD[group['groupHardLevel']],
                    ITEMS_BY_ID[sea_war.ITEM]['paramTime'])
    _replace_state(save, state)


def player_update(save, codec):
    with save.lock:
        state = save.reload()
        data = _encode_self_player(state, state['ow_endless_runtime'], codec)
        return 1277, codec.field(1, data), None


def changes(save, codec, previous, inventory, *, refresh=False):
    with save.lock:
        state = save.reload()
        rt = state.get('ow_endless_runtime', {})
        if state.get('endless_runtime', {}).get('current_mode') != 2 or not rt:
            return ()
        packets = []
        if inventory:
            packets.append((1253, b''.join(codec.field(1, _encode_item(int(k), v, codec))
                                           for k, v in rt['items'].items()), None))
        count = rt.get('sea_seq', 0) - previous
        if count > 0:
            rows = rt['war_info_list'][-count:]
            actors = sea_war.roster(rt, state['uid'])
            for uid in sorted({w[k] for w in rows for k in ('uid', 'target_id')}):
                if uid in actors:
                    data = _encode_self_player({'uid': uid}, actors[uid], codec)
                    packets.append((1277, codec.field(1, data), None))
            for row in rows:
                packets.append((1274, codec.field(1, _encode_war_info(row, codec)), None))
            # 1277 updates GroupInfo but the visible leaderboard repaints on 1252.
            # Never regenerate level data while the player is in a map.
            if refresh and not rt.get('active_battle'):
                snap = deepcopy(rt)
                group = GROUPS_BY_LEVEL[snap['group']]
                bots = _encode_bots(state['uid'], snap, group, snap['world_time'],
                                    state['main']['level'], codec, 8, 9)
                packets.append(_ranking_packet(state, snap, group, bots, 0, codec))
        return tuple(packets)
