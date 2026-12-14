"""Build local activation and time-limited hunt rules from the supplied 2.9 tables."""
import argparse
import json
import re
from pathlib import Path


def generate(source):
    import UnityPy
    from generate_openworld_catalog import _extract_reward
    names = {'AvatarSampleData', 'MaterialUseData', 'MaterialData', 'TextMap',
             'OWActivitySchedule', 'OWActivityBossRating', 'OWActivityPhase', 'RewardData'}
    tables = {obj.peek_name(): obj.read_typetree()['itemList'] for obj in UnityPy.load(str(source)).objects
              if obj.type.name == 'MonoBehaviour' and obj.peek_name() in names}
    text = {r['ID']: r['Text'] for r in tables['TextMap']}
    materials = {r['ID']: r for r in tables['MaterialData']}
    uses = {r['useID']: r for r in tables['MaterialUseData'] if r['useType'] == 6}
    cards, unresolved = {}, {}
    for row in tables['AvatarSampleData']:
        if row['type'] != 1:
            continue
        sample, mid = row['avatarSampleID'], row['materialID']
        material = materials[mid]
        use = uses[material['useID']]
        duration = re.search(r'(\d+)天', text.get(material['displayTitle'], ''))
        if not duration or use['paraStr'] != [str(sample)] or sample in cards:
            unresolved[mid] = dict(sample=sample, use=use['paraStr'], duration_known=bool(duration))
            continue
        cards[sample] = dict(material=mid, avatar=row['avatarID'], days=int(duration[1]),
                             minimum=use['useMin'], maximum=use['useMax'])
    ratings = {r['RatingID']: [r['TimeLimit'], r['RatingReward']] for r in tables['OWActivityBossRating']}
    rewards = {r['RewardID']: _extract_reward(r) for r in tables['RewardData']
               if r['RewardID'] in {v[1] for v in ratings.values()}}
    phases = {r['PhaseID']: r['ParaString'] for r in tables['OWActivityPhase']}
    maps = {r['MapID']: {'ratings': r['RatingIDList'],
                          'phases': {i: phases[i] for i in r['PhaseIDList']}}
            for r in tables['OWActivitySchedule']}
    if not cards or any(rid not in rewards for _, rid in ratings.values()):
        raise ValueError('incomplete catalog')
    return dict(cards=cards, unresolved=unresolved, ratings=ratings, maps=maps, rewards=rewards)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('source', type=Path)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent/'fixtures'/'r30_catalog.json')
    args = parser.parse_args()
    data = generate(args.source)
    args.output.write_text(json.dumps(data, indent=2, sort_keys=True) + '\n', encoding='utf8')
    print({k: len(v) for k, v in data.items()})
