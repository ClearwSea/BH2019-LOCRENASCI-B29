"""JP profile requests and team notification backed by the account save.

Field numbers are extracted from the JP ARMv7 ProtoMember constructors.
"""
from copy import deepcopy
from modules29 import presets_gm


def _profile(save, body, c, key, limit, response):
    fail = lambda: (response, c.field(1, 2), 2)
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or not isinstance(req[1][0], bytes):
        return fail()
    try:
        value = req[1][0].decode('utf8').strip()
        if not value or len(value.encode('utf-16-le')) // 2 > limit:
            return fail()
    except UnicodeError:
        return fail()
    with save.lock:
        state = deepcopy(save.reload())
        state['main'][key] = value
        presets_gm.replace_state(save, state)
    return response, c.field(1, 0), 0


def nickname(save, body, c, catalog):
    return _profile(save, body, c, 'nickname', 8, 21)


def self_desc(save, body, c, catalog):
    return _profile(save, body, c, 'self_desc', 30, 79)


def assistant_avatar(save, body, c, catalog):
    fail = lambda: (272, c.field(1, 1), 1)
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or type(req[1][0]) is not int:
        return fail()
    aid = req[1][0]
    with save.lock:
        state = deepcopy(save.reload())
        if not any(a['id'] == aid and a.get('star', 0) for a in state['avatars']):
            return fail()
        state['main']['assistant_avatar_id'] = aid
        presets_gm.replace_state(save, state)
    return 272, c.field(1, 0), 0


def update_team(save, body, c, catalog):
    """Notify 49 is one-way; invalid notifications do not mutate state."""
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or not isinstance(req[1][0], bytes):
        return False
    team = c.decode(req[1][0])
    if set(team) - {1, 2} or len(team.get(1, [])) != 1 or type(team[1][0]) is not int:
        return False
    ids = c.numeric_list(team, 2)
    from modules29 import awake
    if not 1 <= len(ids) <= 3 or len(ids) != len(set(ids)) or awake.conflict(ids):
        return False
    with save.lock:
        state = deepcopy(save.reload())
        owned = {a['id'] for a in state['avatars'] if a.get('star', 0)}
        if not set(ids) <= owned:
            return False
        rows = state.setdefault('teams', [])
        rows[:] = [row for row in rows if row['stage_type'] != team[1][0]]
        rows.append({'stage_type': team[1][0], 'avatar_ids': ids})
        presets_gm.replace_state(save, state)
    return True


def update_custom_team(save, body, c, catalog):
    fail = lambda: (270, c.field(1, 1), 1)
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or not isinstance(req[1][0], bytes):
        return fail()
    team = c.decode(req[1][0])
    if set(team) - {1, 2, 3} or len(team.get(1, [])) != 1 or type(team[1][0]) is not int:
        return fail()
    if len(team.get(2, [])) > 1 or any(not isinstance(x, bytes) for x in team.get(2, [])):
        return fail()
    try:
        name = team[2][0].decode('utf8') if 2 in team else None
        ids = c.numeric_list(team, 3)
    except (UnicodeError, ValueError):
        return fail()
    from modules29 import awake
    if not 1 <= len(ids) <= 3 or len(ids) != len(set(ids)) or awake.conflict(ids):
        return fail()
    with save.lock:
        state = deepcopy(save.reload())
        if not set(ids) <= {a['id'] for a in state['avatars'] if a.get('star', 0)}:
            return fail()
        row = {'team_id': team[1][0], 'avatar_ids': ids}
        if name is not None: row['name'] = name
        rows = state.setdefault('custom_teams', [])
        rows[:] = [x for x in rows if x['team_id'] != row['team_id']]
        rows.append(row)
        presets_gm.replace_state(save, state)
    return 270, c.field(1, 0), 0


def change_player_card(save, body, c, catalog):
    """582 ChangePlayerCardReq -> 583 ChangePlayerCardRsp."""
    fail = lambda: (583, c.field(1, 1), 1)
    req = c.decode(body)
    if set(req) - {1, 2, 3}:
        return fail()
    card_type = req.get(1, [0])[0]
    if not isinstance(card_type, int):
        return fail()
    try:
        slots = c.numeric_list(req, 2)
    except ValueError:
        return fail()
    msg_config = req.get(3, [None])[0]
    if msg_config is not None and not isinstance(msg_config, int):
        return fail()
    with save.lock:
        state = deepcopy(save.reload())
        card = state.setdefault(
            'player_card',
            {'avatar_ids': [0, 0, 0], 'medal_ids': [0, 0, 0], 'messages': []},
        )
        if card_type == 1:
            owned = {a['id'] for a in state.get('avatars', []) if a.get('star', 0)}
            padded = (list(slots) + [0, 0, 0])[:3]
            if any(aid and aid not in owned for aid in padded):
                return fail()
            card['avatar_ids'] = padded
            slots = padded
        elif card_type == 2:
            padded = (list(slots) + [0, 0, 0])[:3]
            card['medal_ids'] = padded
            slots = padded
        elif card_type == 3 and msg_config is not None:
            card['msg_config'] = msg_config
        presets_gm.replace_state(save, state)
    reply = bytearray(c.field(1, 0))
    if card_type:
        reply.extend(c.field(2, card_type))
    for slot in slots:
        reply.extend(c.field(3, slot))
    if msg_config is not None:
        reply.extend(c.field(4, msg_config))
    return 583, bytes(reply), 0
