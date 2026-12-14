"""Project 2.9 ExtraStoryAchieve through actual mission, stage and reward tables."""
import json
import sys
from pathlib import Path


def generate(source):
    import UnityPy
    names = {'ExtraStoryAchieve', 'MissionData', 'RewardData', 'StageData_Main'}
    tables = {o.peek_name(): o.read_typetree()['itemList'] for o in UnityPy.load(source).objects
              if o.type.name == 'MonoBehaviour' and o.peek_name() in names}
    catalog = json.loads((OUT.parent / 'stage_extra_catalog.json').read_bytes())
    groups = {r['groupId']: r for r in catalog['achieve_groups']}
    missions = {r['id']: r for r in tables['MissionData']}
    rewards = {r['RewardID']: r for r in tables['RewardData']}
    tags = {r['levelId']: r['tag'] for r in tables['StageData_Main']}
    rows = []
    for link in tables['ExtraStoryAchieve']:
        mid, gid = link['missionId'], link['groupId']
        m, group = missions[mid], groups[gid]
        way, param = m['finishWay'], m['finishParaInt']
        args = [int(x) for x in m['finishParaStr'].split(',') if x]
        stages = [s['levelId'] for s in catalog['stages'].values()
                  if s['areaId'] == group['areaId'] and s['chapterId'] == group['chapterId']
                  and (way == 71 or (way == 123 and s['levelId'] in args)
                       or (way in (51, 63, 148) and param in tags[s['levelId']]))]
        rw = rewards[m['rewardId']]
        if not stages or m['isAutoReward'] or (way == 123 and stages != args):
            raise ValueError((mid, stages))
        items = [{'id': rw[f'RewardItem{i}ID'], 'num': rw[f'RewardItem{i}Num']}
                 for i in range(1, 6) if rw[f'RewardItem{i}ID'] and rw[f'RewardItem{i}Num']]
        reward = dict(scoin=rw['RewardSCoin'], hcoin=rw['RewardHCoin'], exp=rw['RewardExp'],
                      stamina=rw['RewardStamina'], friends_point=rw.get('RewardFriendsPoint', 0), items=items)
        if not any(reward.values()):
            raise ValueError(mid)
        rows.append(dict(id=mid, group=gid, way=way, param=param, args=args, stages=stages,
                         target=m['totalProgress'], reward=reward))
    if len({r['id'] for r in rows}) != 97:
        raise ValueError('incomplete 2.9 mission catalog')
    return rows


OUT = Path(__file__).parent / 'fixtures' / 'chronicle_missions.json'
if __name__ == '__main__':
    OUT.write_text(json.dumps(generate(sys.argv[1]), ensure_ascii=False, indent=2) + '\n', encoding='utf8')


