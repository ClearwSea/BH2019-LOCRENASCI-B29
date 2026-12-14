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


def player_detail(save, body, c, catalog):
    """72 GetPlayerDetailDataReq -> 73 GetPlayerDetailDataRsp."""
    req = c.decode(body) if body else {}
    target_vals = req.get(1, [])
    if len(target_vals) != 1 or not isinstance(target_vals[0], int):
        return 73, c.field(1, 1), 1
    friend = assistant(target_vals[0])
    if friend is None:
        return 73, c.field(1, 1), 1
    return 73, c.field(1, 0) + c.field(2, _encode_detail(friend['detail'], c)), 0


def other_player_card(save, body, c, catalog):
    """590 GetOtherPlayerCardDataReq -> 591 GetOtherPlayerCardDataRsp."""
    req = c.decode(body) if body else {}
    target_vals = req.get(1, [])
    if len(target_vals) != 1 or not isinstance(target_vals[0], int):
        return 591, c.field(1, 1), 1
    target = target_vals[0]
    friend = assistant(target)
    if friend is None:
        return 591, c.field(1, 1) + c.field(2, target), 1
    msg_data = c.field(1, 0) + c.field(2, 1)
    card_data = c.field(1, target) + c.field(4, msg_data) + c.field(5, 0)
    reply = (
        c.field(1, 0)
        + c.field(2, target)
        + c.field(3, card_data)
        + c.field(4, _encode_detail(friend['detail'], c))
    )
    return 591, reply, 0
