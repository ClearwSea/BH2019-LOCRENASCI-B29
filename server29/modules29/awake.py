"""JP AvatarExData: one earned level per pair, independent stars and equipment."""
import json
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'fixtures'
PAIRS = json.loads((ROOT / 'awake62.json').read_bytes())
PARTNER = {}
LINKS = []
for pair in PAIRS:
    left, right = pair['avatarIDList']
    PARTNER[left], PARTNER[right] = right, left
    for link in pair['commonSubSkillList']:
        LINKS.append(tuple(tuple(map(int, link[k].split('-'))) for k in ('Skill1', 'Skill2')))


def conflict(ids):
    present = set(ids)
    return any(PARTNER.get(i, -1) in present for i in present)


def cap(avatar, row):
    limit = 0
    rank = row['unlockStar']
    stars = {r['level']: r['starNeed'] for r in row['upLevelStarNeedList']}
    for lv in range(1, row['maxLv'] + 1):
        rank = max(rank, stars.get(lv, 0))
        if avatar['star'] < rank or avatar['level'] < row['unlockLv'] + row['unlockLvAdd'] * (lv - 1):
            break
        limit = lv
    return limit


def set_level(avatar, sid, sub, value):
    skills = avatar.setdefault('skill_list', [])
    skill = next((s for s in skills if s['skill_id'] == sid), None)
    if skill is None:
        skill = dict(skill_id=sid, sub_skill_list=[])
        skills.append(skill)
    rows = skill.setdefault('sub_skill_list', [])
    row = next((r for r in rows if r['sub_skill_id'] == sub), None)
    if row is None:
        row = dict(sub_skill_id=sub, is_mask=False)
        rows.append(row)
    row['level'] = value


@lru_cache(maxsize=1)
def sub_table():
    from modules29.presets_gm import CATALOG
    return {r['avatarSubSkillId']: r for r in CATALOG['AvatarSubSkillData']}


def sync(state):
    """Merge divergent legacy rows without adding progress or emitting rewards."""
    owned = {a['id']: a for a in state.get('avatars', ()) if a.get('star')}
    for pair in PAIRS:
        a, b = (owned.get(i) for i in pair['avatarIDList'])
        if not a or not b:
            continue
        high = max((v.get('level', 1), v.get('exp', 0)) for v in (a, b))
        for v in (a, b):
            if (v.get('level', 1), v.get('exp', 0)) < high:
                v['level'], v['exp'] = high
    levels = {(a['id'], sk['skill_id'], r['sub_skill_id']): r['level']
              for a in owned.values() for sk in a.get('skill_list', ())
              for r in sk.get('sub_skill_list', ())}
    for left, right in LINKS:
        if left[0] not in owned or right[0] not in owned:
            continue
        high = max(levels.get(left, 0), levels.get(right, 0))
        for key in (left, right):
            if high <= levels.get(key, 0):
                continue
            aid, sid, sub = key
            allowed = min(high, cap(owned[aid], sub_table()[sub]))
            if allowed > levels.get(key, 0):
                set_level(owned[aid], sid, sub, allowed)
