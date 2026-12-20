"""2.9 MapLevelData / MapSkillData for Schicksal HQ only."""
import json
from pathlib import Path

DATA = json.loads((Path(__file__).resolve().parents[1]/'fixtures/world56.json').read_bytes())
LEVELS = {int(i): pair for i,pair in DATA['levels'].items()}
SKILLS = {int(i): spec for i,spec in DATA['skills'].items()}
MAX = max(LEVELS)


def normalize(ms):
    level = max(1,min(MAX,int(ms.get('tech_level',1))))
    ms['tech_level'] = level
    unlocked = {s for s in ms.get('unlock_skill_list',()) if s in SKILLS}
    unlocked.update(s for s,(lv,_,_,_,kind) in SKILLS.items() if not kind and lv<=level)
    ms['unlock_skill_list'] = sorted(unlocked)


def initialize(ms, full=False):
    level = MAX if full else 1
    ms.update(tech_level=level,tech_exp=0,tech_skill_point=sum(LEVELS[i][1] for i in range(1,level+1)),
              unlock_skill_list=[])
    normalize(ms)


def earn(ms, chips):
    if ms['map_id'] != 2 or chips <= 0:
        return
    normalize(ms)
    if ms['tech_level'] >= MAX:
        return
    ms['tech_exp'] += chips * DATA['exp_per_chip']
    while ms['tech_level'] < MAX:
        need = LEVELS[ms['tech_level']][0]
        if ms['tech_exp'] < need:
            break
        ms['tech_exp'] -= need
        ms['tech_level'] += 1
        ms['tech_skill_point'] += LEVELS[ms['tech_level']][1]
        normalize(ms)
    if ms['tech_level'] == MAX:
        ms['tech_exp'] = 0


def reward(ms, reward, *, minimum=1):
    # Only newly earned chips contribute automatically. No deduction from old bags.
    # Offline floor for eligible HQ actions with no chip in the reward table.
    chips = sum(x.get('num', x.get('count', 0)) for x in reward.get('items', ()) if x['id'] == 5402)
    earn(ms, max(minimum, chips))


def learn(ms, skill_id, finished):
    normalize(ms)
    if skill_id not in SKILLS or skill_id in ms['unlock_skill_list']:
        return False
    level, prev, cost, story, kind = SKILLS[skill_id]
    if not kind or ms['tech_level'] < level or ms['tech_skill_point'] < cost:
        return False
    if (prev and prev not in ms['unlock_skill_list']) or (story and story not in finished):
        return False
    ms['tech_skill_point'] -= cost
    ms['unlock_skill_list'].append(skill_id)
    return True

