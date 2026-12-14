"""Generate the ordinary story and mainline step catalog from 2.9 Excel."""
import argparse
import json
from pathlib import Path


TABLES = {'LinearMissionData', 'MainlineStepMissionData', 'MissionData',
          'RewardData', 'StageData_Main', 'WeaponData', 'StigmataData'}
REWARD_FIELDS = {
    'exp': 'RewardExp', 'scoin': 'RewardSCoin', 'hcoin': 'RewardHCoin',
    'stamina': 'RewardStamina', 'skill_point': 'RewardSkillPoint',
    'friends_point': 'RewardFriendPoint',
}
OUT = Path(__file__).resolve().parent / 'fixtures' / 'story_missions.json'


def generate(source):
    import UnityPy

    tables = {}
    for obj in UnityPy.load(str(source)).objects:
        if obj.type.name == 'MonoBehaviour' and obj.peek_name() in TABLES:
            name = obj.peek_name()
            if name in tables:
                raise ValueError(f'duplicate table: {name}')
            tables[name] = obj.read_typetree()['itemList']
    missions = {r['id']: r for r in tables['MissionData']}
    rewards = {r['RewardID']: r for r in tables['RewardData']}
    stages = {r['levelId']: r for r in tables['StageData_Main']}

    def project(row):
        raw = rewards[row['rewardId']]
        reward = {key: raw[col] for key, col in REWARD_FIELDS.items() if raw[col]}
        items = [[raw[f'RewardItem{i}ID'], raw[f'RewardItem{i}Level'], raw[f'RewardItem{i}Num']]
                 for i in range(1, 6)]
        if row['isAutoReward'] or raw['RewardDutyPoint'] or any(bool(mid) != bool(n) for mid, _, n in items):
            raise ValueError(f'unsupported mission reward: {row["id"]}')
        if any(item[0] for item in items):
            reward['items'] = [item for item in items if item[0]]
        return dict(id=row['id'], way=row['finishWay'], param=row['finishParaInt'],
                    arg=row['finishParaStr'], target=row['totalProgress'],
                    reward_id=row['rewardId'], reward=reward)

    linear = []
    for link in tables['LinearMissionData']:
        row = missions[link['MissionID']]
        sid = row['finishParaInt']
        if (row['type'], row['subType'], row['finishWay']) != (1, 0, 180):
            continue
        if not (10101 <= sid < 40000 and stages.get(sid, {}).get('difficulty') in (1, 2, 3)):
            continue
        linear.append(dict(project(row), previous=link['PreMissionId'], level=link['MinLevel']))
    seen = {0}
    for row in linear:
        if row['previous'] not in seen or row['id'] in seen:
            raise ValueError(f'invalid linear predecessor: {row["id"]}')
        seen.add(row['id'])

    steps = []
    for s in tables['MainlineStepMissionData']:
        if s['preStepID'] != (steps[-1]['id'] if steps else 0):
            raise ValueError(f'invalid step predecessor: {s["stepID"]}')
        rows = [project(missions[mid]) for mid in s['missionIDList']]
        for row in rows:
            if row['id'] in seen or (row['way'] == 180 and row['param'] not in stages):
                raise ValueError(f'invalid step mission: {row["id"]}')
            seen.add(row['id'])
        steps.append(dict(id=s['stepID'], force_close_level=s['forceClosedLevel'], missions=rows))

    gear_ids = {int(part) for s in steps for r in s['missions'] if r['way'] in (223, 224, 225)
                for part in r['arg'].split(',') if part}
    equipment = {r['ID']: [r[column], r['rarity']]
                 for table, column in (('WeaponData', 'weaponMainID'), ('StigmataData', 'stigmataMainID'))
                 for r in tables[table] if r[column] in gear_ids}
    if {main_id for main_id, _ in equipment.values()} != gear_ids:
        raise ValueError('unknown equipment mission target')
    if (len(linear), len(steps), len(seen) - 1) != (41, 131, 309):
        raise ValueError(f'changed mission count: {len(linear)}, {len(steps)}, {len(seen) - 1}')
    return dict(linear=linear, steps=steps, equipment=equipment)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, default=OUT)
    args = parser.parse_args()
    data = generate(args.source)
    encode = lambda value: json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    with args.output.open('w', encoding='utf-8', newline='\n') as stream:
        stream.write('{\n"linear":[\n' + ',\n'.join(map(encode, data['linear'])))
        stream.write('\n],\n"steps":[\n' + ',\n'.join(map(encode, data['steps'])))
        stream.write('\n],\n"equipment":' + encode(data['equipment']) + '\n}\n')


if __name__ == '__main__':
    main()
