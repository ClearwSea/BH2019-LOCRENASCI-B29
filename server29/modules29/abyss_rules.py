"""Tower inventory and effect parameters shared by captains and rivals."""

STRENGTH = 70001
WEAKNESS = 70002
HIDE = 70015
RESIST = 70016
SUMMIT = 70017

STRENGTH_SECONDS = 90
WEAKNESS_SECONDS = 7200
WEAKNESS_FLOORS = 1
BOMB_SECONDS = 5400
BOMB_RANGE = {70003: 3, 70008: 5}  # B29 compares floors, not positions on the board.
BOMB_LIMIT = 1
BOMB_FLOORS = {70003: 1, 70008: 3}
HIDE_SECONDS = 1800
SUMMIT_SECONDS = 300
TRAP_CHARGES = 1
TARGET_COOLDOWN_SECONDS = 60

_EFFECT_CHARGES = {STRENGTH: 1, RESIST: 3, 70018: 1, 70019: 1, 70020: 1, 70021: 1}
SINGLE_USE = {STRENGTH, 70018, 70019, 70020, 70021}
# 710xx variants and 72017 are not ordinary floor drops.
USABLE = (70001, 70002, 70003, 70008, 70013, 70014, 70015, 70016, 70018, 70019, 70020, 70021)


def effect_charges(item_id):
    return _EFFECT_CHARGES.get(item_id, 0)


def eligible_ids(catalog):
    return [item_id for item_id in catalog['item_ids'] if item_id != SUMMIT]


def initial_items(catalog):
    return {str(item_id): 1 for item_id in eligible_ids(catalog)}


def drop_id(catalog, floor):
    ids = eligible_ids(catalog)
    if not ids:
        raise ValueError('Endless catalog has no eligible rewards')
    if floor < 1:
        raise ValueError('Endless floor must be positive')
    return ids[(floor - 1) % len(ids)]


def grant_summit(s, now):
    """Apply the one-time summit effect and report whether it was granted."""
    if s.get('summit_granted'):
        return False
    s['summit_granted'] = True
    expires = now + SUMMIT_SECONDS
    if expires > s.get('hidden_until', 0):
        s['hidden_until'] = expires
        s['hidden_item'] = SUMMIT
    return True


TRAPS = (70013, 70014)


def weaken(target, now):
    effects = target.setdefault('effects', [])
    if any(e['item_id'] == WEAKNESS and e['expire_time'] > now for e in effects):
        return False
    effects[:] = [e for e in effects if e['item_id'] != WEAKNESS]
    effects.append(dict(item_id=WEAKNESS, effect_times=WEAKNESS_FLOORS,
                        expire_time=now + WEAKNESS_SECONDS))
    return True


def place_trap(s, uid, floor, item, now):
    traps = s.setdefault('traps', {})
    if item not in TRAPS or str(floor) in traps or not 1 <= floor <= s["floor_cap"]:
        return False
    traps[str(floor)] = dict(uid=uid, item_id=item, placed_at=now)
    return True


def take_trap(s, uid, floor, now):
    traps = s.get('traps', {})
    trap = traps.get(str(floor))
    if trap and trap['uid'] != uid and trap['placed_at'] <= now:
        return traps.pop(str(floor))['item_id']
