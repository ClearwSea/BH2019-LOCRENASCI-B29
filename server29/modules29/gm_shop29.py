"""GM equipment slots backed by the same products as the native shop."""
import json
from pathlib import Path

from modules29 import shop29
from modules29.presets_gm import ROWS


WEAPON_GROUPS = ('双枪', '太刀', '重炮', '大剑', '十字架', '拳套', '镰刀')
STIGMATA_SET = '圣痕套装'
STIGMATA_PIECE = '散件圣痕'
EXCHANGE = '置换空间'

_LEGACY_GOODS = json.loads(
    (Path(__file__).resolve().parents[1] / 'fixtures/gm_shop_goods29.json').read_text(encoding='utf8')
)['goods']
_LEGACY_ITEMS = {str(row['ID']): row['ItemID'] for row in _LEGACY_GOODS}
_LEGACY_DEFAULTS = {}
for _row in sorted(_LEGACY_GOODS, key=lambda row: row['ID']):
    if _row['ItemNum'] != 1 or _row['ItemLevel'] < 1:
        continue
    _weapon = ROWS['WeaponData'].get(_row['ItemID'])
    _group = WEAPON_GROUPS[_weapon['baseType'] - 1] if _weapon else STIGMATA_PIECE
    _LEGACY_DEFAULTS.setdefault(_group, str(_row['ID']))


def catalog(prototype):
    prototype = prototype or {}
    roots = prototype.get('gearRoots', {})
    meta = {row['id']: row['name'] for row in prototype.get('catalog', []) if row.get('gear')}
    choices = {group: {} for group in (*WEAPON_GROUPS, STIGMATA_SET, STIGMATA_PIECE, EXCHANGE)}
    items = set()
    sets = {}
    weapon_default = stigmata_default = None
    aliases = shop29.CATALOG.get('aliases', {})
    for gid, row in sorted(shop29.GOODS.items()):
        shelf, kind, item = row['shelf'], row['kind'], row['item_id']
        if (shelf, kind) not in ((3, 'weapon'), (4, 'stigmata')) or row['item_num'] != 1:
            continue
        if item in items or aliases.get(str(gid), gid) != gid:
            continue

        key = str(gid)
        root = roots.get(str(item), item)
        choice = {'title': meta.get(root, str(item)), 'items': [item]}
        items.add(item)
        if kind == 'weapon':
            base = ROWS['WeaponData'][item]['baseType']
            choices[WEAPON_GROUPS[base - 1]][key] = choice
            weapon_default = weapon_default or key
        else:
            choices[STIGMATA_PIECE][key] = choice
            stigmata_default = stigmata_default or key
            equip = ROWS['StigmataData'][item]
            if equip['setID']:
                sets.setdefault(equip['setID'], {}).setdefault(equip['baseType'], key)
        choices[EXCHANGE][key] = choice

    for set_id, parts in sets.items():
        if not {1, 2, 3} <= parts.keys():
            continue
        pieces = [choices[STIGMATA_PIECE][parts[pos]] for pos in (1, 2, 3)]
        choices[STIGMATA_SET][f'set:{set_id}'] = {
            'title': pieces[0]['title'],
            'items': [piece['items'][0] for piece in pieces],
        }

    slots = []
    for group in (*WEAPON_GROUPS, STIGMATA_SET, STIGMATA_PIECE):
        if choices[group]:
            # Older saves only stored explicit replacements. Keep their implicit
            # choice if the original item still has a purchasable listing.
            default = _canonical_choice(_LEGACY_DEFAULTS.get(group), choices[group])
            slots.append({'key': group, 'group': group, 'title': group,
                          'default': default or next(iter(choices[group])),
                          'shop': 3 if group in WEAPON_GROUPS else 4})
    for id_, title, default in (('1', '置换槽位一', weapon_default),
                                ('2', '置换槽位二', stigmata_default)):
        if default is not None:
            slots.append({'key': f'{EXCHANGE}:{id_}', 'group': EXCHANGE,
                          'title': title, 'default': default, 'shop': 6})
    return slots, choices


def _canonical_choice(value, choices):
    if not isinstance(value, str):
        return None
    if value in choices:
        return value
    alias = shop29.CATALOG.get('aliases', {}).get(value)
    if alias is not None and str(alias) in choices:
        return str(alias)
    item = _LEGACY_ITEMS.get(value)
    if item is not None:
        return next((key for key, choice in choices.items() if choice['items'] == [item]), None)
    return None


def selected(state, prototype, layout=None):
    slots, choices = catalog(prototype) if layout is None else layout
    saved = state.get('gm_shop_selection', {})
    if not isinstance(saved, dict):
        saved = {}

    result = {}
    used = {group: set() for group in choices}
    for slot in slots:
        key, group = slot['key'], slot['group']
        value = _canonical_choice(saved.get(key), choices[group])
        if value is not None and value not in used[group]:
            result[key] = value
            used[group].add(value)
    for slot in slots:
        key, group = slot['key'], slot['group']
        if key not in result:
            default = slot['default']
            if default in used[group]:
                default = next(choice for choice in choices[group] if choice not in used[group])
            result[key] = default
            used[group].add(default)
    return result


def replace(state, prototype, key, target, expected):
    layout = catalog(prototype)
    slots, choices = layout
    slot = next((slot for slot in slots if slot['key'] == key), None)
    if slot is None:
        raise ValueError('invalid or stale shop selection')
    group = slot['group']
    current = selected(state, prototype, layout)
    if (_canonical_choice(expected, choices[group]) != current[key]
            or not isinstance(target, str) or target not in choices[group]
            or any(current[other['key']] == target for other in slots
                   if other['group'] == group and other['key'] != key)):
        raise ValueError('invalid or stale shop selection')
    if not isinstance(state.get('gm_shop_selection'), dict):
        state['gm_shop_selection'] = {}
    state['gm_shop_selection'][key] = target
    if slot['shop'] in (3, 4) and current[key] != target:
        # The selected goods move to the first page when the shop is reopened.
        state.get('shop_runtime', {}).get('offsets', {}).pop(str(slot['shop']), None)


def shelf_goods(state, prototype, sid):
    """Return selected product IDs in slot order, with at most one per item."""
    if sid not in (3, 4, 6):
        return []
    projection = catalog(prototype)
    slots, choices = projection
    selection = selected(state, prototype, projection)
    by_item = {choice['items'][0]: int(key) for key, choice in choices[EXCHANGE].items()}
    return list(dict.fromkeys(
        by_item[item]
        for slot in slots if slot['shop'] == sid
        for item in choices[slot['group']][selection[slot['key']]]['items']
    ))
