"""JP 2.9 gacha display encoding (63), using the shared local pool catalog."""

import os
from handshake29 import dynamic_assets_enabled
from modules29 import supply_movie


def display(state, c, is_all, requested_type, pools):
    """Encode gacha pool tabs and sub-tabs. Pools and pity are supplied by the draw implementation."""
    f = c.field
    result = f(1, 0)
    tab_specs = (
        (2, 2),    # Standard Valkyrie (hcoin_gacha_data)
        (10, 10),  # Standard Equipment (hcoin_noup_gacha_data_list)
        (1, 3),    # Friend Supply (friends_point_gacha_data)
        (3, 4),    # Focused A (special_hcoin_gacha_data_list)
        (12, 15),  # Focused B (special_2_gacha_data_list)
        (5, 6),    # Expansion Valkyrie (custom_gacha_data_list, GACHA_CUSTOM_1)
        (7, 6),    # Expansion Equipment (custom_gacha_data_list, GACHA_CUSTOM_3)
    )
    for kind, tag in tab_specs:
        if str(kind) not in pools:
            continue
        p = pools[str(kind)]
        if state['main']['level'] < p.get('unlock_level', 9):
            continue
        content = p['content']
        if p.get('theme') and kind in (5,7,3,12):
            key = p['theme']
            version = key[1]+'.'+key[2]
            phase = {'E26':' 一期','E26s':' 二期','P26':' 一期','P26s':' 二期'}.get(key,'')
            if kind == 7:
                # CustomTab draws the description on top of the equipment icons.
                p = dict(p, title=content.removesuffix(' UP'))
                content = ''
            else:
                p = dict(p, title=version+phase+' · '+p['title'])
            if kind==5 and supply_movie.prepare(key):
                p=dict(p,gacha_id=65,title=content)
        if kind in (3, 12):
            remaining = max(0, p['pity'] - state.get('gacha_ten_pity', {}).get(str(kind), state.get('gacha_pity', {}).get(str(kind), 0)))
            content += f'\n四星保底：剩余 {remaining} 次'
        default_image = p.get('image', '')
        title_image = p.get('title_image', '')
        if not dynamic_assets_enabled():
            default_image = p.get('image_fallback', default_image)
            title_image = p.get('title_image_fallback', title_image)
        image = os.environ.get(f'BH3_GACHA_IMAGE_{kind}', default_image)
        common = f(1, title_image) + f(2, image) + f(3, p['title']) + f(4, content)
        for avatar in p.get('up_avatars', []):
            common += f(5, avatar)
        for weapon in p.get('up_weapons', []):
            common += f(6, f(1, weapon) + f(2, 1))
        for stigmata in p.get('up_stigmata', []):
            common += f(7, f(1, stigmata) + f(2, 1))
        if p.get('rule'):
            common += f(8, p['rule'])
        if p.get('gacha_id'):
            common += f(15, p['gacha_id'])
        entry = f(1, common)
        if kind == 1:
            entry += f(2, p['cost'])
        elif kind in (2, 3, 10, 12):
            entry += f(2, p['cost']) + f(3, p['ticket'])
            if kind in (3, 10, 12):
                entry += f(4, p['end']) + f(5, p['begin'])
            if kind in (3, 12):
                entry += f(11, max(0, p['pity'] - state.get('gacha_ten_pity', {}).get(str(kind), state.get('gacha_pity', {}).get(str(kind), 0))))
        else:
            counter = state.get('gacha_pity', {}).get(str(kind), 0)
            protect_type = p.get('protect_display_type', 1)
            entry += f(2, p['cost']) + f(3, p['ticket']) + f(4, p['ticket']) + f(5, 1)
            entry += f(6, 1) + f(7, p['end']) + f(8, p['begin']) + f(9, kind)
            entry += f(13, p['pity']) + f(14, counter) + f(15, protect_type)
            if p.get('up_avatars'):
                entry += f(16, p['up_avatars'][0])
            for key_item in p.get('display_key_items', []):
                entry += f(21, key_item)
        result += f(tag, entry)
    return result + f(8, state['gacha_random']) + f(11, is_all) + f(12, requested_type)
