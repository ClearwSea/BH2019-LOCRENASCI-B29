"""Preset local virtual friends (ported from 1.9) for assistant selection & friend lists."""
from copy import deepcopy
from functools import lru_cache
import json
from pathlib import Path
import time

_PROFILE_FILE = Path(__file__).resolve().parent.parent / 'fixtures' / 'virtual_friend_profiles.json'


@lru_cache(maxsize=1)
def _raw_profiles() -> tuple[dict, ...]:
    if not _PROFILE_FILE.exists():
        return ()
    rows = json.loads(_PROFILE_FILE.read_text(encoding='utf8')).get('profiles', [])
    if len({row['brief']['uid'] for row in rows}) != len(rows):
        raise ValueError('Duplicate local virtual friend UID')
    return tuple(rows)


def profiles() -> list[dict]:
    now = int(time.time())
    rows = [deepcopy(row) for row in _raw_profiles()]
    for row in rows:
        row['brief']['last_login_time'] = now
    return rows


def assistant_uids() -> frozenset[int]:
    return frozenset(int(row['brief']['uid']) for row in _raw_profiles())


def assistant(uid: int) -> dict | None:
    for row in profiles():
        if int(row['brief']['uid']) == int(uid):
            return row
    return None


def _encode_brief(brief: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(brief['uid'])))
    out.extend(c.field(2, str(brief['nickname'])))
    out.extend(c.field(3, int(brief['level'])))
    out.extend(c.field(4, int(brief['avatar_id'])))
    out.extend(c.field(5, int(brief['avatar_star'])))
    if brief.get('avatar_combat'):
        out.extend(c.field(6, int(brief['avatar_combat'])))
    out.extend(c.field(7, int(brief['avatar_level'])))
    out.extend(c.field(10, int(brief.get('last_login_time', int(time.time())))))
    if brief.get('dress_id'):
        out.extend(c.field(11, int(brief['dress_id'])))
    out.extend(c.field(14, int(brief.get('bond', 0))))
    return bytes(out)


def _encode_weapon_detail(item: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(item['id'])))
    out.extend(c.field(2, int(item['level'])))
    if item.get('unique_id'):
        out.extend(c.field(3, int(item['unique_id'])))
    return bytes(out)


def _encode_stigmata_detail(item: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(item['id'])))
    out.extend(c.field(2, int(item['level'])))
    if item.get('unique_id'):
        out.extend(c.field(7, int(item['unique_id'])))
    return bytes(out)


def _encode_avatar_detail(avatar: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(avatar['avatar_id'])))
    out.extend(c.field(2, int(avatar['avatar_star'])))
    out.extend(c.field(3, int(avatar['avatar_level'])))
    if avatar.get('weapon'):
        out.extend(c.field(4, _encode_weapon_detail(avatar['weapon'], c)))
    for idx, tag in ((1, 5), (2, 6), (3, 7)):
        stig = avatar.get(f'stigmata_{idx}')
        if stig:
            out.extend(c.field(tag, _encode_stigmata_detail(stig, c)))
    for skill in avatar.get('skill_list', []):
        sk = bytearray(c.field(1, int(skill['skill_id'])))
        for sub in skill.get('sub_skill_list', []):
            sb = c.field(1, int(sub['sub_skill_id'])) + c.field(2, int(sub['level']))
            if sub.get('is_mask'):
                sb += c.field(3, 1)
            sk.extend(c.field(2, sb))
        out.extend(c.field(8, bytes(sk)))
    if avatar.get('dress_id'):
        out.extend(c.field(9, int(avatar['dress_id'])))
    if avatar.get('avatar_combat'):
        out.extend(c.field(10, int(avatar['avatar_combat'])))
    return bytes(out)


def _encode_detail(detail: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(detail['uid'])))
    out.extend(c.field(2, str(detail['nickname'])))
    out.extend(c.field(3, int(detail['level'])))
    out.extend(c.field(4, _encode_avatar_detail(detail['leader_avatar'], c)))
    out.extend(c.field(5, str(detail.get('self_desc', ''))))
    if 'total_wiki_score' in detail:
        out.extend(c.field(37, detail['total_wiki_score']))
    return bytes(out)


def friend_list(save, body, c, catalog):
    """64 GetFriendListReq -> 65 GetFriendListRsp."""
    rows = profiles()
    out = bytearray(c.field(1, 0))
    for row in rows:
        out.extend(c.field(2, _encode_brief(row['brief'], c)))
    out.extend(c.field(3, 1))  # is_whole_data = True
    out.extend(c.field(4, len(rows)))  # assistant_num
    return 65, bytes(out), 0


def recommend_friend_list(save, body, c, catalog):
    """76 GetRecommendFriendListReq -> 77 GetRecommendFriendListRsp."""
    req = c.decode(body) if body else {}
    excluded = set(c.numeric_list(req, 2))
    out = bytearray(c.field(1, 0))
    for row in profiles():
        if int(row['brief']['uid']) not in excluded:
            out.extend(c.field(2, _encode_brief(row['brief'], c)))
    return 77, bytes(out), 0


def _own_avatar(state, row):
    from modules29.core_skills import display_groups

    def item(collection, key):
        uid = row.get(key)
        return next((r for r in state[collection] if uid and r['unique_id'] == uid), None)

    avatar = dict(avatar_id=row['id'], avatar_star=row['star'], avatar_level=row['level'],
                  dress_id=row.get('dress_id'), skill_list=display_groups(row),
                  avatar_combat=row.get('avatar_combat'),
                  weapon=item('weapons', 'weapon_unique_id'))
    for idx in (1, 2, 3):
        avatar[f'stigmata_{idx}'] = item('stigmata', f'stigmata_unique_id_{idx}')
    return avatar


def _profile(state, target):
    if target != state['uid']:
        friend = assistant(target)
        return (friend['detail'] if friend else None), {}
    owned = {a['id']: a for a in state['avatars'] if a.get('star')}
    if not owned:
        return None, {}
    main = state['main']
    leader = owned.get(main.get('assistant_avatar_id')) or next(iter(owned.values()))
    _, scores = _collection_counts(state)
    return dict(uid=target, nickname=main['nickname'], level=main['level'], total_wiki_score=sum(scores.values()),
                self_desc=main.get('self_desc', ''), leader_avatar=_own_avatar(state, leader)), owned


def player_detail(save, body, c, catalog):
    """72 GetPlayerDetailDataReq -> 73 GetPlayerDetailDataRsp."""
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or type(req[1][0]) is not int:
        return 73, c.field(1, 1), 1
    detail, _ = _profile(save.reload(), req[1][0])
    if detail is None:
        return 73, c.field(1, 1), 1
    return 73, c.field(1, 0) + c.field(2, _encode_detail(detail, c)), 0


def other_player_card(save, body, c, catalog):
    """590 GetOtherPlayerCardDataReq -> 591 GetOtherPlayerCardDataRsp."""
    from modules29.social import visible_card_slots
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or type(req[1][0]) is not int:
        return 591, c.field(1, 1), 1
    target = req[1][0]
    state = save.reload()
    detail, owned = _profile(state, target)
    if detail is None:
        return 591, c.field(1, 1) + c.field(2, target), 1
    card_data = c.field(1, target)
    config = 1
    if owned:
        avatars, medals = visible_card_slots(state)
        for index, aid in enumerate(avatars):
            if aid:
                avatar = _encode_avatar_detail(_own_avatar(state, owned[aid]), c)
                card_data += c.field(2, c.field(1, index) + c.field(2, avatar))
        for index, mid in enumerate(medals):
            if mid:
                card_data += c.field(3, c.field(1, index) + c.field(2, mid))
        config = state.get('player_card', {}).get('msg_config', 1)
    msg_data = c.field(1, 0) + c.field(2, config)
    card_data += c.field(4, msg_data) + c.field(5, 0)
    reply = (c.field(1, 0) + c.field(2, target) + c.field(3, card_data)
             + c.field(4, _encode_detail(detail, c)))
    return 591, reply, 0


def _record_panels(state, c):
    """Read recorded results only. Inspecting one's card must not settle a season."""
    now = int(time.time())
    rt = state.get('endless_runtime', {})
    sea = state.get('ow_endless_runtime', {})
    if rt.get('current_mode') == 2:
        rt = sea
    out = bytearray()
    if rt.get('begin', 0) <= now < rt.get('end', 0) and rt.get('group'):
        value = rt.get('progress', rt.get('score', 0))
        high = rt.get('max_progress', rt.get('max_score', 0))
        if value or high:
            result = (c.field(1, state['uid']) + c.field(2, value)
                      + c.field(3, rt.get('progress_time', 0)) + c.field(6, high))
            out.extend(c.field(4, c.field(1, rt['group']) + c.field(2, result)))
    boss = state.get('exboss_runtime', {})
    if boss.get('begin', 0) <= now < boss.get('end', 0):
        rows = [r for r in boss.get('bosses', {}).values() if r.get('score', 0) > 0]
        if rows:
            arena = c.field(2, sum(r['score'] for r in rows))
            for row in rows:
                arena += c.field(3, c.field(1, row['boss_id']) + c.field(2, row['score']))
            out.extend(c.field(5, arena + c.field(4, boss['rank_id'])))
    return bytes(out)


def _collection_counts(state):
    """Offline display only. No ranking, score reward or ownership is written."""
    from modules29.social import medals
    owned = [a for a in state['avatars'] if a.get('star')]
    counts = {
        2: len({r['id'] for r in state['stigmata']}),
        3: len({r['id'] for r in state['weapons']}),
        4: len(set(state.get('dormitory', {}).get('has_unlock_furniture_id_list', ()))),
        5: state.get('wiki_cg_count', 0),
        6: len(medals(state)),
        8: len({item for a in owned for item in a.get('dress_list', ()) if item}),
        10: len(owned),
    }
    # Missing WIKI_ALL leaves JP's prefab (white tile and 1000000 points)
    # unchanged. With no saved ranking, count one point per known entry in
    # WikiType categories with a nonzero WikiCollectionCoef. Avatar and
    # achievement counts are not scored. This does not award a Wiki rating.
    scores = {key: count if key in (2, 3, 4, 5, 6, 8) else 0 for key, count in counts.items()}
    return counts, scores


def _collection_panel(state, c):
    counts, scores = _collection_counts(state)
    total = sum(scores.values())
    data = c.field(6, c.field(1, 1) + c.field(2, sum(counts.values())) + c.field(3, total))
    for key, count in counts.items():
        data += c.field(6, c.field(1, key) + c.field(2, count) + c.field(3, scores[key]))
    return data


def show_profile(save, body, c, catalog):
    """1771 GetSnsShowDataReq for the local record and collection tabs (SUCC=1)."""
    req = c.decode(body)
    fail = 1772, c.field(1, 2), 2
    if (set(req) - {1, 2, 3, 4} or not {1, 2} <= set(req)
            or any(len(v) != 1 or type(v[0]) is not int for v in req.values())):
        return fail
    section, target = req[1][0], req[2][0]
    state = save.reload()
    if target != state['uid'] or section not in (2, 3):
        return fail
    data = _record_panels(state, c) if section == 2 else _collection_panel(state, c)
    payload = (c.field(1, 1) + c.field(2, section) + c.field(3, target)
               + data + c.field(9, state['main']['level']))
    return 1772, payload, 1
