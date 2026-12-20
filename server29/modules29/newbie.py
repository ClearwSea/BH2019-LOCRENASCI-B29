"""Seven login days and captain milestones, from the 2.9 NewbieGuide reward tables."""
from copy import deepcopy
import json
from pathlib import Path

from modules29 import daily, presets_gm

REWARDS = json.loads((Path(__file__).resolve().parents[1] / 'fixtures' / 'newbie_rewards.json').read_text('utf8'))


def _observe(state):
    today = daily.business_date().isoformat()
    rt = state.setdefault('newbie_runtime', {
        'active': state['main']['level'] <= 15, 'login_days': 0,
        'last_login_date': '', 'taken_days': [], 'taken_levels': [],
    })
    if rt['active'] and rt['login_days'] < len(REWARDS['day']) and today > rt['last_login_date']:
        from datetime import date
        last = rt['last_login_date']
        if last and (date.fromisoformat(today) - date.fromisoformat(last)).days > 1:
            # Preserve earned login rewards. The final card requires a seven-day streak.
            rt['streak'] = 0
        rt['streak'] = rt.get('streak', rt['login_days']) + 1
        rt['last_login_date'] = today
        rt['login_days'] = max(rt['login_days'], rt['streak'])
    return rt


def touch_login(save):
    with save.lock:
        original = save.reload()
        state = deepcopy(original)
        # Early auto-created accounts lack the nine initialization responses.
        legacy = ('id_validation' in state and 'local_snapshots' not in state
                  and 'local_config' not in state and 'player_card' not in state)
        if legacy:
            template = json.loads((Path(__file__).resolve().parents[1] / 'fixtures' / 'save_v29.json').read_text('utf8'))
            for key in ('local_snapshots', 'local_config', 'player_card', 'client_settings'):
                state.setdefault(key, template[key])
            for key in ('skill_point', 'skill_point_limit'):
                state['main'].setdefault(key, template['main'][key])
        rt = _observe(state)
        # Do not rewrite an established high-level account just because it logged in.
        if (legacy or rt['active']) and original != state:
            presets_gm.replace_state(save, state)
        return rt


def _response(rt, c):
    result = c.field(1, 0) + c.field(2, rt['login_days'])
    for tag, key in ((3, 'taken_days'), (4, 'taken_levels')):
        result += b''.join(c.field(tag, x) for x in rt[key])
    return 335, result, 0


def snapshot(state, c):
    """Refresh the open client without recording a login or delivering pending gear."""
    view = {'main': state['main']}
    if 'newbie_runtime' in state:
        view['newbie_runtime'] = deepcopy(state['newbie_runtime'])
    return _response(_observe(view), c)


def query(save, body, c, catalog):
    if c.decode(body):
        return 335, c.field(1, 1), 1
    with save.lock:
        daily.retry_signin_pending(save, c, catalog)
        return _response(touch_login(save), c)


def _claim(save, body, c, catalog, kind):
    req = c.decode(body)
    rsp = 337 if kind == 'day' else 339
    if set(req) != {1} or len(req[1]) != 1 or type(req[1][0]) is not int:
        return rsp, c.field(1, 1), 1
    ident = req[1][0]
    fail = rsp, c.field(1, 1) + c.field(2, ident), 1
    row = REWARDS[kind].get(str(ident))
    if not row:
        return fail
    with save.lock:
        state = deepcopy(save.reload())
        rt = _observe(state)
        taken = rt['taken_days' if kind == 'day' else 'taken_levels']
        if ident in taken:
            return fail
        if kind == 'day':
            if ident > rt['login_days'] or ident != len(taken) + 1:
                return fail
        elif ident > state['main']['level']:
            return fail
        points = row['RewardSkillPoint']
        spec = daily.reward_spec(dict(row, RewardSkillPoint=0))
        for i, item in enumerate(spec.get('items', ()), 1):
            if row[f'RewardItem{i}Level']:
                item['level'] = row[f'RewardItem{i}Level']
        wire = daily.apply_signin_reward(state, spec, catalog, c)
        if points:
            total = state['main'].get('skill_point', 0) + points
            if total > 0xffffffff:
                return fail
            state['main']['skill_point'] = total
            wire += c.field(5, points)
        taken.append(ident)
        taken.sort()
        presets_gm.replace_state(save, state)
        return rsp, c.field(1, 0) + c.field(2, ident) + c.field(3, wire), 0


def login_reward(save, body, c, catalog):
    return _claim(save, body, c, catalog, 'day')


def level_reward(save, body, c, catalog):
    return _claim(save, body, c, catalog, 'level')
