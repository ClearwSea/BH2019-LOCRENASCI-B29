"""Old Infinity Abyss (endless_type=1) battle, settlement, HP, reward & GM runtime."""
from copy import deepcopy
from datetime import datetime
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import time

from modules29 import abyss_rivals as rivals, abyss_rules as rules, abyss_war as war
from modules29 import daily, local_modes, missions_mail

_FIXTURES = Path(__file__).resolve().parent.parent / 'fixtures'
CATALOG = json.loads((_FIXTURES / 'endless_catalog.json').read_text(encoding='utf8'))
GROUPS_BY_LEVEL = {int(g['groupLevel']): g for g in CATALOG['groups']}
PLAYER_GROUPS = CATALOG['player_groups']
BASE_REWARDS = CATALOG['base_rewards']
REWARDS = CATALOG['rewards']
VALID_SIN_TYPES = {int(t['endlessType']) for t in CATALOG['types']} or {1}

_INFINITE_LEADERS = ('第二名别凹了？', '差一秒你不凹？', '没第一我睡不着啊！！')


@lru_cache(maxsize=1)
def _endless_bot_names() -> tuple[str, ...]:
    names = tuple(json.loads((_FIXTURES / 'endless-bot-names.json').read_bytes())['names'])
    if len(set(names)) < 19 or not all(isinstance(n, str) and n for n in names):
        raise ValueError('invalid Endless opponent name catalog')
    return names


def _replace_state(save, state):
    cur = save.reload()
    cur.clear()
    cur.update(state)
    save.commit()


def _grant_catalog_reward(state, reward, catalog, codec):
    """Apply a catalog reward using the common inventory and resource limits."""
    converted = {key: int(reward.get(key, 0)) for key in ('hcoin', 'scoin', 'stamina')}
    converted['items'] = [
        {'kind': 'material', 'id': int(item['id']), 'count': int(item['num'])}
        for item in reward.get('items', [])
    ]
    # RewardData contains items in field 7. Reward IDs belong to the outer response.
    return daily.apply_timed_reward(state, converted, catalog, codec)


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


def _period_window(now=None):
    dt = datetime.fromtimestamp(now, local_modes.ZONE) if isinstance(now, (int, float)) else now
    base = local_modes.endless({'main': {'level': 80}}, dt)
    if base:
        return base['begin'], base['end']
    t = int(now) if isinstance(now, (int, float)) else int(time.time())
    return t - 3600, t + 3 * 86400


def ranking(uid, value, stamp, rows):
    entries = [(-points, when, actor) for actor, _, points, when in rows]
    entries.append((-value, stamp, uid))
    return {actor: rank for rank, (_, _, actor) in enumerate(sorted(entries), 1)}


def settle_season(state, rt, group, groups, default, mode, opponents):
    level = group['groupLevel']
    key, clock = ('progress', 'progress_time') if mode == 1 else ('score', 'score_time')
    value = rt.get(key, 0)
    # Older snapshots sometimes contain only a high-water mark.
    if not value and not rt.get('bombed_num') and not rt.get('invasions'):
        value = rt['max_' + key]
    uid = int(state['uid'])
    rank = ranking(uid, value, rt.get(clock, rt['end']),
                   opponents(uid, rt, group, rt['end']))[uid]
    old = state.get('endless_runtime', {})
    chosen = old.get('previous_mode', mode)
    if mode == 2 and old.get('begin') == rt['begin']:
        chosen = old.get('current_mode') or old.get('last_mode') or old.get('select_type', mode)
    delta = 1 if rank <= group['promoteRank'] else -1 if rank >= group['demoteRank'] else 0
    if groups.get(level + delta, {}).get('playerGroup') != group['playerGroup'] or chosen != mode:
        delta = 0
    target = level + delta if group['playerGroup'] == default['playerGroup'] else default['groupLevel']
    field = {1: 'promoteRewardID', 0: 'normalRewardID', -1: 'demoteRewardID'}[delta]
    rid = group.get(field)
    if mode == 1 and delta == 1 and not rid:
        # EndlessGroup.prototeRewardID was misspelled in the source table.
        # Its nonzero promotion IDs match OWEndlessGroup in all nine tiers.
        from modules29 import ow_endless
        rid = ow_endless.GROUPS_BY_LEVEL[level]['promoteRewardID']
    rid = rid or group['normalRewardID']
    rt['last_reward'] = dict(begin_time=rt['begin'], group_level=level, rank=rank,
                             progress_or_score=value, reward_type=2-delta,
                             reward_id=rid, cur_group_level=target)
    if chosen == mode and rt['begin'] > state.get('abyss_paid_period', 0):
        # Queue only the selected side. A later empty week must not erase an unpaid win.
        state.setdefault('abyss_payouts', {}).setdefault(str(rt['begin']), [mode, rid])
    return target


def season_time(state, now):
    """Use the same observed clock for both ladders and for the entry gate."""
    for key in ('endless_runtime', 'ow_endless_runtime'):
        now = rivals.effective_time(state.get(key, {}), now)
    return now


def _ensure_runtime(state: dict, now: int | None = None):
    now = int(time.time()) if now is None else int(now)
    level = int(state['main']['level'])
    default_group = _default_group_for_level(level)
    if default_group is None:
        return None, None, now
    now = season_time(state, now)
    begin, end = _period_window(now)
    rt = state.setdefault('endless_runtime', {})
    if rt.get('begin') != begin or rt.get('end') != end:
        # A reservation request may be the only action in an entire period.
        # Close an existing Sea ledger while its original choice is still known.
        sea = state.get('ow_endless_runtime', {})
        if sea.get('begin') and sea['begin'] < begin:
            from modules29 import ow_endless
            ow_endless._ensure_runtime(state, now)
        # 1268 is the NEXT period reservation, never the current entry.
        if rt.get('begin'):
            rt['previous_mode'] = rt.get('current_mode') or rt.get('last_mode') or rt.get('select_type', 1)
        reserved = rt.pop('reserved_mode', 0)
        rt['current_mode'] = reserved if rt.get('end') == begin else 0
        rt.pop('last_mode', None)
        rt.pop('reselect_pending', None)
        # Rollover from previous cycle if player had progress
        if rt.get('begin') and rt.get('max_progress', 0) > 0:
            prev_group = GROUPS_BY_LEVEL.get(int(rt.get('group', 0)))
            if prev_group is None:
                raise ValueError('invalid saved endless group for previous reward')
            advance_roster(int(state['uid']), rt, prev_group, rt['end'])
            war.settle(state, rt, rt['end'])
            prev_group_lv = settle_season(
                state, rt, prev_group, GROUPS_BY_LEVEL, default_group, 1, _endless_opponents)
        else:
            rt.pop('last_reward', None)
            prev_group_lv = int(rt.get('group', default_group['groupLevel']))
        prev_group = GROUPS_BY_LEVEL.get(prev_group_lv)
        if prev_group is None or prev_group['playerGroup'] != default_group['playerGroup']:
            prev_group_lv = int(default_group['groupLevel'])
        rivals.reset(rt, True)
        rt['begin'] = begin
        rt['end'] = end
        rt['group'] = prev_group_lv
        rt.setdefault('sin_type', 1)
        rt.pop('best_seconds', None)
        rt['progress'] = 0
        rt['max_progress'] = 0
        rt['progress_time'] = begin
        rt['reward_progress'] = 0
        rt['claimed_floors'] = []
        rt['hp'] = []
        rt['active'] = None
        rt['last_end'] = None
        rt['items'] = {}
        rt.pop('supply_version', None)
        rt.setdefault('select_type', 1)
    group = GROUPS_BY_LEVEL.get(int(rt.get('group', default_group['groupLevel'])))
    if group is None:
        raise ValueError('invalid saved endless group')
    # Repair old empty wrong-bracket saves without changing an active season.
    activity = ('progress', 'max_progress', 'reward_progress', 'claimed_floors',
                'hp', 'active', 'last_end')
    if (group['playerGroup'] != default_group['playerGroup']
            and not any(rt.get(k) for k in activity)):
        group = default_group
    rt['group'] = int(group['groupLevel'])
    if int(rt.get('sin_type', 1)) not in VALID_SIN_TYPES:
        rt['sin_type'] = 1
    rt['world_time'] = now
    advance_roster(int(state['uid']), rt, group, now)
    war.settle(state, rt, now)
    _tick_hp_recovery(rt, now)
    return rt, group, now


_RECOVERY_INTERVAL = 60


def _tick_hp_recovery(rt: dict, now: int):
    """Advance only server timers. Old clients sent process-dependent values in field 3."""
    for row in rt.get('hp', []):
        hp = int(row.get('hp_percent', 100))
        dead = hp == 0 or bool(row.get('is_die'))
        if dead:
            hp = 0
        due = int(row.get('next_recover_time', 0))
        if hp == 100:
            due = 0
        elif due <= 0 or due > now + _RECOVERY_INTERVAL or due < rt['begin']:
            # Repair old saves once. Do not grant decades of retrospective ticks.
            due = now + _RECOVERY_INTERVAL
        elif now >= due:
            ticks = 1 + (now - due) // _RECOVERY_INTERVAL
            hp = min(100, (50 if dead else hp) + ticks * 10)
            dead = False
            due = 0 if hp == 100 else due + ticks * _RECOVERY_INTERVAL
        row.update(hp_percent=hp, is_die=dead, next_recover_time=due)


def _temperature(rt: dict, group: dict) -> int:
    override = rt.get('hard_level_override')
    if isinstance(override, int) and override > 0:
        return override * 1000 if override < 1000 else override
    return int(round(float(group.get('baseHardLevel', 10.0)) * 1000))


def _bot_seed(*parts) -> int:
    return int(hashlib.sha256(':'.join(str(p) for p in parts).encode('utf-8')).hexdigest()[:12], 16)


def advance_roster(uid, rt, group, now):
    key = [uid, rt['begin'], 1, group['groupLevel']]
    if rt.get('bot_group') != key:
        if 'bot_group' in rt:
            for field in ('turn', 'retry_at', 'decision_at', 'best_seconds'):
                rt.pop(field, None)
            rt.update(bots=[], traps={}, bombs=[], wars=[], cooldowns={})
        rt['bot_group'] = key
    rt['floor_cap'] = group['maxLevel']
    for field in ('effects', 'wars', 'bombs'):
        rt.setdefault(field, [])
    for field in ('cooldowns', 'traps', 'items'):
        rt.setdefault(field, {})
    rt.setdefault('interaction_time', 0)
    rt.setdefault('hidden_until', 0)
    if not rt.get('supply_version'):
        for item in rules.USABLE:
            rt['items'].setdefault(str(item), 1)
            for bot in rt.get('bots', []):
                bot['items'].setdefault(str(item), 1)
        rt['supply_version'] = 1
    rt['effects'] = [fx for fx in rt['effects'] if not fx['expire_time'] or fx['expire_time'] > now]
    catalog = dict(bot_names=_endless_bot_names(), floors=rt['floor_cap'],
                   item_ids=rules.USABLE)
    rivals.advance({'uid': uid}, rt, now, catalog, _INFINITE_LEADERS, rt.get('best_seconds'))


def _endless_opponents(uid, rt, group, now):
    if group['groupLevel'] != rt['group']:
        rt = dict(group=group['groupLevel'], begin=rt['begin'], end=rt['end'], bots=[])
    advance_roster(uid, rt, group, now)
    for bot in rt['bots']:
        yield bot['uid'], bot['nickname'], bot['progress'], bot['progress_time']


def ranks(state, rt):
    return ranking(state['uid'], rt['progress'], rt['progress_time'],
                   ((b['uid'], b['nickname'], b['progress'], b['progress_time']) for b in rt['bots']))


def heartbeat(save, session, now):
    with save.lock:
        state = deepcopy(save.reload())
        rt = state.get('endless_runtime', {})
        if rt.get('current_mode') == 2:
            from modules29 import ow_endless
            return ow_endless.heartbeat(save, state, rt, session, now)
        if rt.get('current_mode') != 1 or not rt.get('max_progress'):
            return
        if rivals.sample(rt, session, now):
            rt, group, now = _ensure_runtime(state, now)
            if group:
                war.act(state, rt, now, ranks(state, rt))
                _replace_state(save, state)


def _actor_wire(uid, actor, rt, codec):
    return (codec.field(1, uid) + codec.field(2, actor['progress'])
            + codec.field(3, actor['progress_time'])
            + war.encode_activity(rt, uid, actor, rt['world_time'], codec)
            + codec.field(6, actor['max_progress'])
            + codec.field(10, actor.get('reward_progress', 0)))


def changes(save, codec, previous, inventory=False):
    with save.lock:
        state = save.reload()
        rt = state.get('endless_runtime', {})
        if not rt.get('bots') or rt.get('current_mode') == 2:
            return ()
        packets = []
        if inventory:
            packets.append((152, war.inventory(rt, codec, 1), None))
        n = rt.get('war_sequence', 0) - previous
        if n > 0:
            events = rt['wars'][-n:]
            actors = war.actors(state, rt)
            for uid in sorted({i for w in events for i in (w['uid'], w['target_uid'])}):
                if uid in actors:
                    packets.append((151, codec.field(1, _actor_wire(uid, actors[uid], rt, codec)), None))
            for w in events:
                packets.append((153, codec.field(1, war.encode_report(w, codec)), None))
        return tuple(packets)


def _encode_bots(uid: int, rt: dict, group: dict, now: int, player_level: int, codec, player_tag: int, brief_tag: int) -> bytes:
    out = bytearray()
    if group['groupLevel'] != rt['group']:
        rt = dict(group=group['groupLevel'], begin=rt['begin'], end=rt['end'], bots=[], world_time=now)
    advance_roster(uid, rt, group, now)
    for bot in rt['bots']:
        bot_uid, name = bot['uid'], bot['nickname']
        p = _actor_wire(bot_uid, bot, rt, codec)
        b = (
            codec.field(1, bot_uid)
            + codec.field(2, name)
            + codec.field(3, player_level)
            + codec.field(4, 101)
            + codec.field(5, 1)
            + codec.field(7, player_level)
        )
        out.extend(codec.field(player_tag, p))
        out.extend(codec.field(brief_tag, b))
    return bytes(out)


def _encode_self_brief(state: dict, codec) -> bytes:
    uid = int(state['uid'])
    main = state['main']
    aid = int(main.get('assistant_avatar_id', 0))
    avatar = next((a for a in state.get('avatars', []) if a['id'] == aid and a.get('star', 0)), None)
    brief = codec.field(1, uid) + codec.field(2, str(main.get('nickname', ''))) + codec.field(3, int(main['level']))
    if avatar is not None:
        brief += codec.field(4, aid) + codec.field(5, int(avatar['star'])) + codec.field(7, int(avatar['level']))
        if 'dress_id' in avatar:
            brief += codec.field(11, int(avatar['dress_id']))
    return brief


def period_changed(state, advertised=None):
    """Detect stale boards before a read can select the next period implicitly."""
    if _default_group_for_level(state['main']['level']) is None:
        return False
    begin, _ = _period_window(season_time(state, int(time.time())))
    return bool((advertised and advertised != begin) or any(
        state.get(key, {}).get('begin') not in (None, 0, begin)
        for key in ('endless_runtime', 'ow_endless_runtime')))


def enter(save, mode, codec, catalog, *, preview=False):
    """Only a standalone ranking request consumes the choice, never the paired preview."""
    from modules29 import ow_endless
    with save.lock:
        # Direct callers may reach the stale board before any 1264 or heartbeat.
        # Commit both ledgers even if the reserved mode rejects this old request.
        if period_changed(save.reload()):
            if status(save, b'', codec, catalog)[2]:
                return (140 if mode == 1 else 1252), codec.field(1, 1), 1
            if not save.data['endless_runtime'].get('current_mode'):
                preview = True
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None:
            return (140 if mode == 1 else 1252), codec.field(1, 2), 2
        current = rt.get('current_mode', 0)
        if not preview and current and current != mode:
            return (140 if mode == 1 else 1252), codec.field(1, 3), 3
        handler = data if mode == 1 else ow_endless.data
        result = handler(save, b'', codec, catalog)
        if not preview and not current and result[2] == 0:
            state = deepcopy(save.reload())
            rt, _, _ = _ensure_runtime(state, now)
            rt['current_mode'] = mode
            rt.pop('reselect_pending', None)
            rt.pop('last_mode', None)
            _replace_state(save, state)
        return result


def denied(state, cmd, body, codec):
    """Enforce the same choice on gameplay, including cached UI and shared map commands."""
    if cmd in (141, 143, 147, 149, 219):
        mode = 1
    elif cmd in (1254, 1256, 1258, 1260, 1262, 1266, 1270, 1272, 1275, 1278, 1280, 1282):
        mode = 2
    elif cmd == 1201:
        mode = codec.decode(body).get(1, [0])[0]
    elif cmd in (511, 513, 515, 537, 1053):
        req = codec.decode(body)
        tag = {513: 3, 515: 6, 537: 5}.get(cmd, 1)
        default = 301 if cmd == 513 and 3011 <= req.get(2, [0])[0] <= 3018 else 1
        if req.get(tag, [default])[0] != 301:
            return False
        mode = 2
    else:
        return False
    rt = state.get('endless_runtime', {})
    begin, _ = _period_window(season_time(state, int(time.time())))
    if rt.get('begin') != begin:
        current = rt.get('reserved_mode', 0) if rt.get('end') == begin else 0
    else:
        current = rt.get('current_mode', 0)
        if rt.get('reselect_pending'):
            return True
    return bool(current and mode and mode != current)


def _pay_pending(state, rt, ow_rt, codec, catalog):
    from modules29 import ow_endless
    pending = state.get('abyss_payouts', {})
    for period in sorted(pending, key=int):
        side, rid = pending[period]
        if int(period) <= state.get('abyss_paid_period', 0):
            del pending[period]
            continue
        target = rt if side == 1 else ow_rt
        reward = REWARDS.get(str(rid)) or ow_endless.REWARDS.get(str(rid))
        if reward is None:
            return False
        try:
            state.setdefault("materials", [])
            # MedalData.timeType=2, during=10080 minutes, counted from settlement.
            medals = {101030, 101031, 101032}
            items = reward['items']
            regular = [item for item in items if item['id'] not in medals]
            wire = _grant_catalog_reward(state, dict(reward, items=regular), catalog, codec)
            for item in items:
                if item['id'] in medals:
                    until = _period_window(int(period))[1] + 10080 * 60
                    expiries = state.setdefault('abyss_medals', {})
                    key = str(item['id'])
                    expiries[key] = max(expiries.get(key, 0), until)
                    wire += codec.field(7, codec.field(1, item['id']) + codec.field(2, 1)
                                        + codec.field(3, item['num']))
        except ValueError:
            return False
        record = target.get('last_reward', {})
        if str(record.get('begin_time')) == period:
            record['delivery'] = wire.hex()
        state['abyss_paid_period'] = int(period)
        del pending[period]
    return True


def status(save, body, codec, catalog):
    """GetEndlessStatusReq (1264) -> GetEndlessStatusRsp (1265)."""
    from modules29 import ow_endless
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None:
            return 1265, codec.field(1, 0) + codec.field(3, 0), 0
        ow_entry = ow_endless.status_entry(state, codec, now)
        # The JP client may only query status, without asking for packet 145.
        if not _pay_pending(state, rt, state['ow_endless_runtime'], codec, catalog):
            return 1265, codec.field(1, 1), 1
        _replace_state(save, state)
    entry = (
        codec.field(1, 1)
        + codec.field(2, int(rt['begin']))
        + codec.field(3, int(rt['end']))
        + codec.field(4, int(rt['end']))
        + codec.field(5, int(rt['sin_type']))
        + codec.field(6, int(rt['max_progress']))
        + codec.field(7, int(rt['group']))
        + codec.field(9, 1)
    )
    current = rt.get('current_mode', 0)
    payload = codec.field(1, 0)
    if current != 2:
        payload += codec.field(2, entry)
    if ow_entry is not None and current != 1:
        payload += codec.field(2, ow_entry)
    sel = int(rt.get('select_type', 1))
    if sel not in (1, 2):
        sel = 1
    payload += codec.field(3, sel)
    return 1265, payload, 0


def select_type(save, body, codec, catalog):
    """SelectEndlessTypeReq (1268) -> SelectEndlessTypeRsp (1269)."""
    from modules29 import ow_endless
    req = codec.decode(body)
    chosen = req.get(1, [0])[0]
    if req.get(1) != [chosen] or chosen not in (1, 2):
        return 1269, codec.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None:
            return 1269, codec.field(1, 1), 1
        rt['select_type'] = chosen
        rt['reserved_mode'] = chosen
        if chosen == 2:
            ow_endless._ensure_runtime(state, now)
        _replace_state(save, state)
    return 1269, codec.field(1, 0), 0


def _self_player(uid, rt, codec):
    return _actor_wire(uid, rt, rt, codec)


def player_update(save, codec):
    # Read committed state without ticking recovery or rolling the period again.
    with save.lock:
        state = save.reload()
        player = _self_player(int(state['uid']), state['endless_runtime'], codec)
        return 151, codec.field(1, player) + codec.field(2, _encode_self_brief(state, codec)), None


def data(save, body, codec, catalog):
    """GetEndlessDataReq (139) -> GetEndlessDataRsp (140)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None:
            return 140, codec.field(1, 1), 1
        _replace_state(save, state)
    uid = int(state['uid'])
    main = state['main']
    player = _self_player(uid, rt, codec)
    top = _top_group_for_player_group(int(group['playerGroup'])) or group
    top_id = int(top['groupLevel'])
    top_count = 20 if top_id == int(rt['group']) else 19
    temp = _temperature(rt, group)
    items_bytes = war.inventory(rt, codec, 9)
    for target, until in rt['cooldowns'].items():
        if until > now:
            items_bytes += codec.field(10, codec.field(1, int(target)) + codec.field(2, until))
    for w in rt['wars']:
        items_bytes += codec.field(11, war.encode_report(w, codec))
    payload = (
        codec.field(1, 0)
        + codec.field(2, int(group['playerGroup']))
        + codec.field(3, int(rt['group']))
        + codec.field(4, int(rt['begin']))
        + codec.field(5, int(rt['end']))
        + codec.field(6, int(rt['end']))
        + codec.field(7, player)
        + codec.field(8, _encode_self_brief(state, codec))
        + _encode_bots(uid, rt, group, now, int(main['level']), codec, 7, 8)
        + items_bytes
        + codec.field(12, uid)
        + codec.field(13, 0)
        + codec.field(14, 0)
        + codec.field(17, _bot_seed(rt['begin'], rt['group']) & 0x7fffffff)
        + codec.field(18, top_id)
        + codec.field(19, top_count)
        + codec.field(20, 0)
        + codec.field(21, int(rt['sin_type']))
        + codec.field(22, rt.get('burst_bomb_num', 0))
        + codec.field(23, rt.get('bombed_num', 0))
        + codec.field(25, int(main['level']))
        + codec.field(26, temp)
    )
    return 140, payload, 0


def top_group(save, body, codec, catalog):
    """GetEndlessTopGroupReq (219) -> GetEndlessTopGroupRsp (220)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None:
            return 220, codec.field(1, 1), 1
        _replace_state(save, state)
    top = _top_group_for_player_group(int(group['playerGroup'])) or group
    temp = _temperature(rt, top)
    payload = (
        codec.field(1, 0)
        + _encode_bots(int(state['uid']), rt, top, now, int(state['main']['level']), codec, 2, 3)
        + (b''.join(codec.field(4, war.encode_report(w, codec)) for w in rt['wars']) if top == group else b'')
        + codec.field(5, temp)
    )
    return 220, payload, 0


def begin(save, body, codec, catalog):
    """EndlessStageBeginReq (141) -> EndlessStageBeginRsp (142)."""
    from modules29 import dispatch_jobs
    req = codec.decode(body)
    team = [int(v) for v in codec.numeric_list(req, 1) if int(v) > 0]
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None:
            return 142, codec.field(1, 1), 1
        owned = {int(a['id']) for a in state.get('avatars', []) if a.get('star', 0)}
        if dispatch_jobs.unavailable(state, team) or not 1 <= len(team) <= 3 or len(set(team)) != len(team) or not set(team) <= owned:
            return 142, codec.field(1, 1), 1
        if any(int(r['avatar_id']) in team and r.get('is_die') for r in rt.get('hp', [])):
            return 142, codec.field(1, 1), 1
        active = rt.get('active')
        if active:
            if active.get('team') != team:
                return 142, codec.field(1, 1), 1
            if active.get('begin_wire'):
                return 142, bytes.fromhex(active['begin_wire']), 0
        floor = min(group['maxLevel'], rt['progress'] + 1)
        buffs = [fx['item_id'] for fx in rt['effects']]
        if rt['progress'] < group['maxLevel']:
            trap = war.player_trap(rt, state['uid'], floor, now)
            if trap and rules.RESIST not in buffs:
                buffs.append(trap)
        rt['active'] = {'team': team, 'floor': floor}
        rt['effects'] = [fx for fx in rt['effects'] if fx['item_id'] not in rules.SINGLE_USE]
        temp = _temperature(rt, group)
        payload = (
            codec.field(1, 0)
            + codec.field(2, floor-1)
            + codec.field(3, int(rt['group']))
            + war.drop(rt, floor, codec)
            + b''.join(codec.field(5, item) for item in buffs)
            + codec.field(6, 0)
            + codec.field(7, int(rt['max_progress']))
            + codec.field(8, 0)
            + codec.field(9, 0)
            + codec.field(10, 0)
            + codec.field(11, int(rt['sin_type']))
            + codec.field(13, max(1, temp // 1000))
        )
        rt['active']['begin_wire'] = payload.hex()
        _replace_state(save, state)
    return 142, payload, 0


def end(save, body, codec, catalog):
    """EndlessStageEndReq (143) -> EndlessStageEndRsp (144)."""
    req = codec.decode(body)
    status_val = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    pass_time = int(req.get(6, [0])[0]) if 6 in req and req[6] else 0
    hps = []
    for raw_hp in req.get(3, []):
        if isinstance(raw_hp, bytes):
            row = codec.decode(raw_hp)
            if 1 in row and row[1]:
                hps.append({
                    'avatar_id': int(row[1][0]),
                    'hp_percent': min(100, max(0, int(row.get(2, [100])[0]))),
                    'is_die': bool(row.get(4, [0])[0]) or int(row.get(2, [100])[0]) == 0,
                    'sp_percent': min(100, max(0, int(row.get(5, [0])[0]))),
                })
    digest = hashlib.sha256(body).hexdigest()
    with save.lock:
        state = deepcopy(save.reload())
        rt, group, now = _ensure_runtime(state)
        if rt is None:
            return 144, codec.field(1, 1), 1
        active = rt.get('active')
        if not active:
            last = rt.get('last_end')
            if isinstance(last, dict) and last.get('digest') == digest:
                return 144, bytes.fromhex(last['response']), 0
            return 144, codec.field(1, 1), 1
        if (status_val not in (1, 2, 3, 4) or len({row['avatar_id'] for row in hps}) != len(hps)
                or ('team' in active and any(row['avatar_id'] not in active['team'] for row in hps))):
            return 144, codec.field(1, 1), 1
        saved_hp = {int(r['avatar_id']): r for r in rt.get('hp', [])}
        for row in hps:
            aid = row['avatar_id']
            if row['is_die']:
                row['hp_percent'] = 0
            row['next_recover_time'] = now + _RECOVERY_INTERVAL if row['hp_percent'] < 100 else 0
            saved_hp[aid] = row
        rt['hp'] = list(saved_hp.values())
        drops = b''
        if status_val == 1:
            war.settle(state, rt, now, victory=True)
            from modules29 import story_missions
            floor = max(1, int(active['floor']) - active.get('lost', 0))
            if floor > rt['progress']:
                story_missions.record_event(state, 350)
            rt['progress'] = min(floor, int(group['maxLevel']))
            rt['max_progress'] = max(int(rt.get('max_progress', 0)), rt['progress'])
            if floor == group['maxLevel'] and 0 < pass_time < rt['end'] - rt['begin']:
                rt['best_seconds'] = min(pass_time, rt.get('best_seconds', pass_time))
            rt['progress_time'] = (rt['begin'] + rt['best_seconds']
                                   if floor == group['maxLevel'] and rt.get('best_seconds') else now)
            if floor == group['maxLevel']:
                rules.grant_summit(rt, now)
            for effect in rt['effects']:
                effect['effect_times'] -= 1
            rt['effects'] = [fx for fx in rt['effects'] if fx['effect_times'] > 0]
            claimed = rt.setdefault('claimed_floors', [])
            if floor not in claimed:
                coin = 1000 * int(group['playerGroup'])
                crystal = 10 if floor % 5 == 0 else 0
                try:
                    missions_mail.grant_earned(state, {'scoin': coin, 'hcoin': crystal}, catalog, codec)
                except ValueError:
                    return 144, codec.field(1, 1), 1
                drops = war.drop(rt, floor, codec)
                item = str(rules.drop_id({'item_ids': rules.USABLE}, floor))
                rt['items'][item] = rt['items'].get(item, 0) + 1
                claimed.append(floor)
        response = (
            codec.field(1, 0)
            + codec.field(2, int(rt['progress']))
            + codec.field(3, status_val)
            + drops
            + codec.field(5, int(rt['group']))
            + codec.field(6, pass_time)
            + codec.field(7, 0)
            + codec.field(8, 0)
            + codec.field(10, int(rt['sin_type']))
        )
        rt['active'] = None
        rt['last_end'] = {'digest': digest, 'response': response.hex()}
        _replace_state(save, state)
    return 144, response, 0


def avatar_hp(save, body, codec, catalog):
    """GetEndlessAvatarHpReq (149) -> GetEndlessAvatarHpRsp (150)."""
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 150, codec.field(1, 1), 1
        _replace_state(save, state)
    return _hp_response(rt, codec)


def hp_update(save, codec, *, refresh=False):
    # 139 and 143 have already committed the current roster. No second tick/write.
    with save.lock:
        rt = save.reload().get('endless_runtime', {})
        if not rt.get('hp'):
            return ()
        if refresh:
            return (avatar_hp(save, b'', codec, None),)
        return (_hp_response(rt, codec),)


def _hp_response(rt, codec):
    payload = bytearray(codec.field(1, 0))
    for row in rt.get('hp', []):
        entry = (
            codec.field(1, int(row['avatar_id']))
            + codec.field(2, int(row['hp_percent']))
            + codec.field(3, int(row.get('next_recover_time', 0)))
            + codec.field(4, int(bool(row.get('is_die'))))
            + codec.field(5, int(row.get('sp_percent', 0)))
        )
        payload.extend(codec.field(2, entry))
    return 150, bytes(payload), 0


def last_reward(save, body, codec, catalog):
    """GetLastEndlessRewardDataReq (145) -> GetLastEndlessRewardDataRsp (146)."""
    from modules29 import ow_endless
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None:
            return 146, codec.field(1, 1), 1
        sel = int(rt.get('previous_mode', rt.get('select_type', 1)))
        ow_rt, _, _ = ow_endless._ensure_runtime(state, now)
        if not _pay_pending(state, rt, ow_rt, codec, catalog):
            return 146, codec.field(1, 1), 1
        _replace_state(save, state)
    if sel == 2:
        lr, etype = (ow_rt or {}).get('last_reward'), 2
    else:
        lr, etype = (rt or {}).get('last_reward'), 1
    if not isinstance(lr, dict):
        return 146, codec.field(1, 0), 0
    payload = (
        codec.field(1, 0)
        + codec.field(2, int(lr.get('begin_time', 0)))
        + codec.field(3, int(lr.get('group_level', 0)))
        + codec.field(4, int(lr.get('rank', 1)))
        + codec.field(5, int(lr.get('progress_or_score', 0)))
        + codec.field(6, int(lr.get('reward_type', 1)))
        + codec.field(7, int(lr.get('reward_id', 0)))
        + (codec.field(8, bytes.fromhex(lr['delivery'])) if lr.get('delivery') else b'')
        + codec.field(9, int(lr.get('cur_group_level', 0)))
        + codec.field(10, etype)
    )
    return 146, payload, 0


def use_item(save, body, codec, catalog):
    """UseEndlessItemReq (147) -> UseEndlessItemRsp (148)."""
    req = codec.decode(body)
    item_id = req.get(1, [0])[0]
    target_uid = req.get(2, [0])[0]
    if type(item_id) is not int or type(target_uid) is not int:
        return 148, codec.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, now = _ensure_runtime(state)
        if rt is None or rt.get('current_mode') == 2:
            return 148, codec.field(1, 1), 1
        result = war.use(state, rt, ranks(state, rt), item_id, target_uid, now)
        if result is None:
            return 148, codec.field(1, 1), 1
        target_uid, frozen = result
        group_lv = rt['group']
        _replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, target_uid)
        + codec.field(3, frozen)
        + codec.field(4, item_id)
        + codec.field(5, group_lv)
    )
    return 148, payload, 0


def take_base_reward(save, body, codec, catalog):
    """TakeEndlessBaseRewardReq (1201) -> TakeEndlessBaseRewardRsp (1202)."""
    req = codec.decode(body)
    req_type = int(req.get(1, [0])[0]) if 1 in req and req[1] else 0
    if req_type == 0:
        with save.lock:
            snap = save.reload()
            rt = snap.get('endless_runtime') or {}
            if (rt.get('current_mode') or rt.get('select_type', 1)) == 2:
                req_type = 2
    if req_type == 2:
        from modules29 import ow_endless
        return ow_endless.take_base_reward(save, body, codec, catalog)
    with save.lock:
        state = deepcopy(save.reload())
        rt, _, _ = _ensure_runtime(state)
        if rt is None:
            return 1202, codec.field(1, 1), 1
        group_lv = int(rt['group'])
        max_prog = int(rt.get('max_progress', 0))
        claimed_prog = int(rt.get('reward_progress', 0))
        eligible = sorted(
            (r for r in BASE_REWARDS if r['groupLevel'] == group_lv and claimed_prog < r['minPassLevel'] <= max_prog),
            key=lambda r: r['minPassLevel'],
        )
        granted_ids = []
        reward_blobs = []
        for row in eligible:
            rid = int(row['rewardID'])
            rdef = REWARDS.get(str(rid))
            if rdef is None:
                return 1202, codec.field(1, 1), 1
            try:
                rb = _grant_catalog_reward(state, rdef, catalog, codec)
            except ValueError:
                return 1202, codec.field(1, 1), 1
            reward_blobs.append(codec.field(3, rb))
            granted_ids.append(rid)
            claimed_prog = int(row['minPassLevel'])
        rt['reward_progress'] = claimed_prog
        _replace_state(save, state)
    payload = (
        codec.field(1, 0)
        + codec.field(2, claimed_prog)
        + b''.join(reward_blobs)
        + b''.join(codec.field(4, rid) for rid in granted_ids)
        + codec.field(5, 1)
    )
    return 1202, payload, 0


def _in_battle(state, rt):
    sea = state.get('ow_endless_runtime') or {}
    return bool(rt.get('active') or (sea.get('begin') == rt['begin'] and (
        sea.get('active_battle') or (sea.get('stage_map') or {}).get('active_stage'))))


def gm_describe(state: dict) -> dict:
    """Return live Old Infinity Abyss state for GM panel."""
    snap = deepcopy(state)
    rt, group, _ = _ensure_runtime(snap)
    if rt is None or group is None:
        return {'available': False}
    pg = int(group['playerGroup'])
    eligible_pg = int(_default_group_for_level(int(snap['main']['level']))['playerGroup'])
    tier_choices = [
        {'group_level': int(g['groupLevel']), 'max_level': int(g['maxLevel']), 'base_temp': int(round(g['baseHardLevel']))}
        for g in sorted((x for x in CATALOG['groups'] if x['playerGroup'] == eligible_pg), key=lambda r: r['groupLevel'])
    ]
    return {
        'available': True,
        'group_level': int(rt['group']),
        'player_group': pg,
        'sin_type': int(rt['sin_type']),
        'progress': int(rt['progress']),
        'max_progress': int(rt['max_progress']),
        'max_level': int(group['maxLevel']),
        'temperature': _temperature(rt, group) // 1000,
        'temperature_override': rt.get('hard_level_override'),
        'current_mode': rt.get('current_mode', 0),
        'interaction_mode': war.mode_for(rt),
        'reselect_pending': bool(rt.get('reselect_pending')),
        'in_battle': _in_battle(snap, rt),
        'reward_progress': int(rt.get('reward_progress', 0)),
        'injured_count': sum(1 for r in rt.get('hp', []) if r.get('hp_percent', 100) < 100 or r.get('is_die')),
        'begin': int(rt['begin']),
        'end': int(rt['end']),
        'tiers': tier_choices,
    }


def gm_apply(state: dict, option: str, value) -> None:
    """Mutate live Old Infinity Abyss runtime state from GM."""
    rt, group, _ = _ensure_runtime(state)
    if rt is None or group is None:
        raise ValueError('endless unavailable for captain level')
    if option == 'endless_interaction':
        if value not in ('standard', 'light', 'peace'):
            raise ValueError('无效的深渊互动设置')
        if _in_battle(state, rt):
            raise ValueError('请先退出深渊战斗')
        rt['interaction_mode'] = value
    elif option == 'endless_reselect':
        if type(value) is not int or value != rt['begin']:
            raise ValueError('深渊已换期，请刷新后重试')
        if _in_battle(state, rt):
            raise ValueError('请先退出深渊战斗')
        if rt.get('current_mode') not in (1, 2):
            raise ValueError('本期已可选择，请进入深渊')
        rt.pop('sample_session', None)
        rt.pop('sample_at', None)
        rt['last_mode'] = rt['current_mode']
        rt['current_mode'] = 0
        rt['reselect_pending'] = True
    elif option == 'temperature':
        if value is None:
            rt.pop('hard_level_override', None)
        else:
            if type(value) is not int or not 1 <= value <= 500:
                raise ValueError('invalid temperature')
            rt['hard_level_override'] = value
    elif option == 'endless_group':
        if _in_battle(state, rt):
            raise ValueError('请先退出深渊战斗')
        if (type(value) is not int or value not in GROUPS_BY_LEVEL
                or GROUPS_BY_LEVEL[value]['playerGroup'] != _default_group_for_level(int(state['main']['level']))['playerGroup']):
            raise ValueError('invalid endless group')
        if max(int(rt['progress']), int(rt['max_progress'])) > int(GROUPS_BY_LEVEL[value]['maxLevel']):
            raise ValueError('endless progress exceeds target group')
        rt['group'] = value
    elif option == 'endless_heal':
        rt['hp'] = []
    elif option == 'endless_reset':
        if _in_battle(state, rt):
            raise ValueError('请先退出深渊战斗')
        rt.update(bombs=[], wars=[], traps={}, effects=[], hidden_until=0, bots=[])
        rt.pop('best_seconds', None)
        rt['progress'] = 0
        rt['max_progress'] = 0
        rt['reward_progress'] = 0
        rt['claimed_floors'] = []
        rt['hp'] = []
        rt['active'] = None
        rt['last_end'] = None
    else:
        raise ValueError('unsupported endless option')
