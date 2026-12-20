"""B29 starter milestones and one-time guide rewards, based on the JP 190 client tables."""
from functools import lru_cache
import json
from pathlib import Path

from modules29.resource_recovery import equipment_limit


def owns(state, aid):
    return any(a['id'] == aid and a.get('star') for a in state['avatars'])


BRONYA_LEVEL = 9
TEAM_GUIDE = 1074


def team_prompt_unavailable(state):
    """The third slot is not a valid tutorial target for every imported team."""
    if not BRONYA_LEVEL <= state['main']['level'] <= 20:
        # TutorialData handles the level gate. Keep the guide armed if the
        # player crosses that gate without logging in again.
        return False
    from modules29 import awake
    team = next((row['avatar_ids'] for row in state.get('teams', ())
                 if row['stage_type'] == 1), [])
    owned = {a['id'] for a in state['avatars'] if a.get('star')}
    return (301 not in owned or len(owned) < 3 or len(team) >= 3
            or not any(not awake.conflict([*team, aid]) for aid in owned.difference(team)))


def cleared(state, sid):
    return any(s['id'] == sid and s.get('is_done') and s.get('progress') == 1
               for s in state.get('stages', ()))


def recruit(state, meta):
    """Create one owned character and starter weapon, preserving a fragment-only row."""
    aid = meta['avatar']
    avatar = next((a for a in state['avatars'] if a['id'] == aid), None)
    if avatar and avatar.get('star'):
        raise ValueError('already owned')
    gear = state['weapons'] + state['stigmata']
    uid = max((g['unique_id'] for g in gear), default=0) + 1
    if len(gear) >= equipment_limit(state) or uid > 0xffffffff:
        raise ValueError('equipment limit')
    if avatar is None:
        avatar = dict(id=aid, fragment=0)
        state['avatars'].append(avatar)
    state['weapons'].append(dict(id=meta['weapon'], unique_id=uid, level=1, exp=0))
    avatar.update(star=meta['star'], level=1, exp=0, weapon_unique_id=uid,
                  stigmata_unique_id_1=0, stigmata_unique_id_2=0, stigmata_unique_id_3=0)
    return avatar


def reconcile(state):
    """Repair missing starters from durable milestones. Retry on the next sync if full."""
    from modules29.shop_supply import AVATARS
    from modules29.story_missions import record_acquisition
    if 'avatars' not in state or 'weapons' not in state:
        return False
    newbie = state.get('newbie_runtime', {})
    milestones = {
        201: cleared(state, 10105) or 10005 in state.get('mission_claims', ())
             or 1054 in state.get('guide_reward_claimed', ()),
        301: state['main']['level'] >= BRONYA_LEVEL,
        112: 7 in newbie.get('taken_days', ()) and not any(
            item['id'] == 60112 for item in state.get('signin_pending', {}).get('items', ())),
    }
    changed = False
    for aid, earned in milestones.items():
        if not earned or owns(state, aid):
            continue
        try:
            recruit(state, AVATARS[60000 + aid])
        except ValueError:
            continue
        record_acquisition(state, 60000 + aid, 1)
        changed = True
    return changed


# TutorialData / RewardData. The special event and open-world guides require
# their own mission evidence. Never infer those rewards from level alone.
# id: (min level, max level, mission, permissible statuses, items)
GUIDES = {
    1054: (0, 80, 10005, (3, 5), ()),  # 60201 is shared with mission 10005
    1061: (7, 80, 10010, (2, 3, 5), ((1101, 1),)),
    1069: (0, 80, 10013, (3, 5), ((30007, 1),)),
    2501: (0, 80, 55021, (2,), ((5566, 10), (5567, 10), (4, 6000))),
    2519: (20, 60, 10001, (2, 3, 5), ((7032, 24),)),
    9076: (0, 80, 17005, (2, 3, 5), ((8102, 50), (8101, 50))),
    9083: (0, 80, 10001, (2, 3, 5), ((4001, 1),)),
    9090: (0, 80, 10001, (2, 3, 5), ((6016, 10), (6015, 20))),
    9534: (0, 80, 10001, (2, 3, 5), ((910, 1),)),
    9562: (0, 80, 10001, (2, 3, 5), ((140215, 1),)),
    9563: (0, 80, 10001, (2, 3, 5), ((140003, 1),)),
    9565: (0, 80, 10001, (2, 3, 5), ((3110, 7), (3108, 300))),
    9576: (0, 80, 10001, (2, 3, 5), ((3108, 2000), (146120, 1), (146620, 1))),
    9580: (0, 80, 10001, (2, 3, 5), ((7234, 6), (7230, 1))),
    9593: (0, 80, 10001, (2, 3, 5), ((112000, 1),)),
    9603: (50, 80, 91509, (3, 5), ((5400, 8),)),  # plus MechData 340105
    9801: (60, 80, 91520, (3, 5), ((7032, 15),)),
    9802: (60, 80, 91521, (3, 5), ((915, 50),)),
    9861: (20, 80, 10001, (3, 5), ((7462, 1),)),
}


def eligible(state, gid):
    from modules29.story_missions import projection
    low, high, mission, statuses, _ = GUIDES[gid]
    if not low <= state['main']['level'] <= high:
        return False
    done = state.get('finished_guides', ())
    # The JP cabin request can arrive before the finish packet, after entering the island.
    if gid not in done and not (gid == 9083 and state.get('island')):
        return False
    if gid == 1054:
        return cleared(state, 10105) and owns(state, 201)
    if gid == 1061:
        return cleared(state, 10109)
    if gid == 1069:
        return cleared(state, 10113)
    if gid == 9076 and state['main']['level'] < 30:
        return False
    if mission in state.get('mission_claims', ()):
        return 5 in statuses
    # Only evaluate the trigger. Do not expose phantom claimable achievements.
    world = state.get('openworld', {})
    if gid == 2501:
        # 55021 triggers only while the second Sakura cycle is still in progress.
        return '1' in world.get('maps', {}) and 207 not in world.get('finish_story_ids', ())
    if gid == 9076:
        return True  # 17005, captain level 30
    if gid == 9603:
        return world.get('maps', {}).get('2', {}).get('tech_level', 0) >= 3
    if gid == 9801:
        # GetDungeonsData compatibility responses are not proof of opening the mode.
        return bool(state.get('dungeons', {}).get('entrance_unlocked'))
    if gid == 9802:
        held = sum(m['num'] for m in state['materials'] if m['id'] == 7521)
        return max(held, state.get('story_mission_events', {}).get('213:7521', 0)) >= 6
    return projection(state)[0].get(mission, (0,))[0] in statuses


def pay(state, gid, codec, catalog):
    from modules29.missions_mail import grant_reward
    from modules29.story_missions import reward_spec
    from modules29.home import DORM_CATALOG
    if (gid not in GUIDES or gid in state.get('guide_reward_claimed', ())
            or not eligible(state, gid)):
        raise ValueError('guide not payable')
    items, furniture = [], []
    for ident, count in GUIDES[gid][4]:
        if str(ident) in DORM_CATALOG['furniture']:
            furniture.append((ident, count))
        else:
            items.append((ident, 1, count))
    spec = reward_spec({'items': items})
    if gid == 9083:
        spec['scoin'] = 5500
    if gid == 9603:
        from modules29.openworld import _next_mecha_uid
        uid = _next_mecha_uid(state)
        if uid > 0xffffffff:
            raise ValueError('mecha uid exhausted')
    wire = grant_reward(state, spec, catalog, codec)
    if gid == 9603:
        state['last_mecha_uid'] = uid
        state.setdefault('mechas', []).append({'unique_id': uid, 'id': 340105})
        wire += codec.field(7, codec.field(1, 340105) + codec.field(2, 1) + codec.field(3, 1))
    for ident, count in furniture:
        depot = state.setdefault('dormitory', {}).setdefault('depot', {})
        depot[str(ident)] = depot.get(str(ident), 0) + count
        wire += codec.field(7, codec.field(1, ident) + codec.field(2, 1) + codec.field(3, count))
    state.setdefault('guide_reward_claimed', []).append(gid)
    return wire


@lru_cache(maxsize=1)
def _legacy_skip_guides():
    path = Path(__file__).resolve().parents[1] / 'fixtures/save_v29_lv80.json'
    return frozenset(json.loads(path.read_bytes())['finished_guides'])


def repair_guides(state, codec):
    """Recover finished tutorials without treating bulk GM flags as gameplay."""
    from save29 import GUIDE_IDS
    done = state.get('finished_guides', ())
    if (state.get('full_tech_preset') or GUIDE_IDS.issubset(done)
            or _legacy_skip_guides().issubset(done)):
        return False
    changed = False
    # The old prompt reported completion on opening an empty selector at
    # 1-10. Re-arm only that non-paying step on a demonstrably early save.
    if (TEAM_GUIDE in done and 1060 in done and cleared(state, 10109)
            and state['main']['level'] < BRONYA_LEVEL and not owns(state, 301)
            and sum(bool(a.get('star')) for a in state['avatars']) < 3):
        state['finished_guides'] = [g for g in done if g != TEAM_GUIDE]
        changed = True
    for gid in GUIDES:
        if gid not in state.get('finished_guides', ()) or gid in state.get('guide_reward_claimed', ()):
            continue
        try:
            pay(state, gid, codec, None)
        except ValueError:
            # Missing prerequisites or capacity. Preserve the receipt for a later retry.
            continue
        changed = True
    return changed
