"""JP profile requests and team notification backed by the account save.

Field numbers are extracted from the JP ARMv7 ProtoMember constructors.
"""
from copy import deepcopy
import time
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


def medals(state):
    now = int(time.time())
    active = {int(k): expiry for k, expiry in state.get('abyss_medals', {}).items() if expiry > now}
    active.update({mid: 0 for mid in state.get('medals', [])})
    return active


def card_slots(values, owned):
    """Keep slot order, including holes left by expired temporary medals."""
    slots = [0, 0, 0]
    for i, ident in enumerate(values[:3]):
        if type(ident) is int and ident in owned and ident not in slots:
            slots[i] = ident
    return slots


def display_access(state):
    """Return valid SNS settings. Early saves contained scalar placeholders."""
    values = {}
    for row in (state.get('client_settings') or {}).get('sns_show_priviledge_list', ()):
        if isinstance(row, dict):
            section = row.get('sns_show_type')
            access = row.get('sns_show_priviledge_state')
            if type(section) is int and section in (2, 3, 4) and type(access) is int and access in (1, 2, 3):
                values[section] = access
    return values


def display_access_wire(state, tag, c, *, defaults=False):
    values = display_access(state)
    # JP sends section 4 on save even though its Message ToggleGroup is
    # inactive. Feeding it back to SetupView throws on both clients. Preserve
    # it in the save for compatibility, expose only the two visible rows.
    sections = (2, 3) if defaults else sorted(values.keys() & {2, 3})
    return b''.join(c.field(tag, c.field(1, key) + c.field(2, values.get(key, 1))) for key in sections)


def save_display_access(save, req, c):
    if set(req) != {1, 3} or not 1 <= len(req[3]) <= 3:
        return False
    edits = {}
    for raw in req[3]:
        if not isinstance(raw, bytes):
            return False
        try:
            item = c.decode(raw)
        except ValueError:
            return False
        if set(item) != {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in item.values()):
            return False
        key, value = item[1][0], item[2][0]
        if key not in (2, 3, 4) or value not in (1, 2, 3) or key in edits:
            return False
        edits[key] = value
    with save.lock:
        state = deepcopy(save.reload())
        values = display_access(state)
        values.update(edits)
        state.setdefault('client_settings', {})['sns_show_priviledge_list'] = [
            dict(sns_show_type=key, sns_show_priviledge_state=value)
            for key, value in sorted(values.items())]
        presets_gm.replace_state(save, state)
    return True


def visible_card_slots(state):
    """Both 581 and 591 retain the same zero-based indexes, including holes."""
    card = state.get('player_card') or {}
    owned = {a['id'] for a in state['avatars'] if a.get('star')}
    return (card_slots(card.get('avatar_ids') or [], owned),
            card_slots(card.get('medal_ids') or [], medals(state)))


def _slot_changes(req, c):
    values = req.get(2, [])
    if not 1 <= len(values) <= 3:
        raise ValueError('slot count')
    if all(type(x) is int for x in values):
        # Legacy local tools send a complete, unpacked replacement.
        return dict(enumerate(values + [0] * (3 - len(values))))
    if any(type(x) is not bytes or not x for x in values):
        raise ValueError('mixed slot formats')
    if len(values) == 1 and values[0][0] not in (8, 16):
        # Packed legacy ID arrays start with 0 or an owned ID, never a slot tag.
        ids = c.numeric_list(req, 2)
        if not 1 <= len(ids) <= 3:
            raise ValueError('packed slot count')
        return dict(enumerate(ids + [0] * (3 - len(ids))))
    changes = {}
    for raw in values:
        slot = c.decode(raw)
        if set(slot) != {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in slot.values()):
            raise ValueError('invalid PlayerCardSlot')
        index = slot[1][0]
        if index not in range(3) or index in changes:
            raise ValueError('invalid slot index')
        changes[index] = slot[2][0]
    return changes


def change_player_card(save, body, c, catalog):
    """582 ChangePlayerCardReq -> 583 ChangePlayerCardRsp."""
    fail = (583, c.field(1, 1), 1)
    req = c.decode(body)
    card_type = req.get(1, [0])[0]
    if req.get(1) != [card_type] or card_type not in (1, 2, 3, 4):
        return fail
    reply = bytearray(c.field(1, 0) + c.field(2, card_type))
    with save.lock:
        state = deepcopy(save.reload())
        card = state.setdefault('player_card', dict(avatar_ids=[0] * 3, medal_ids=[0] * 3, messages=[]))
        if card_type in (1, 2):
            if set(req) != {1, 2}:
                return fail
            try:
                changes = _slot_changes(req, c)
            except ValueError:
                return fail
            key = 'avatar_ids' if card_type == 1 else 'medal_ids'
            owned = ({a['id'] for a in state['avatars'] if a.get('star')}
                     if card_type == 1 else medals(state))
            slots = card_slots(card.get(key) or [], owned)
            for index, ident in changes.items():
                slots[index] = ident
                reply.extend(c.field(3, c.field(1, index) + c.field(2, ident)))
            # Validate after applying all edits. Swaps are legal, duplicates are not.
            if card_slots(slots, owned) != slots:
                return fail
            card[key] = slots
        else:
            if set(req) != {1, 3} or len(req[3]) != 1 or type(req[3][0]) is not int:
                return fail
            config = req[3][0]
            if card_type == 4 and config not in (0, 1, 2):
                return fail
            card['msg_config'] = config
            reply.extend(c.field(4, config))
        presets_gm.replace_state(save, state)
    return 583, bytes(reply), 0
