"""Read CN 2.9 growth records independently of the runtime projection."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from validate_lv80 import REF

KEYS = {
    'AvatarArtifactData': 'ArtifactID', 'AvatarArtifactLevel': 'ID', 'AffixTreeNode': 'id',
    'AffixList': 'affixID', 'StigmataAffix': 'affixID', 'AffixRecycle': 'recycleId',
    'SpecialAffixData': 'id', 'StigmataData': 'ID', 'AvatarSubSkillData': 'avatarSubSkillId',
    'RewardData': 'RewardID', 'DressData': 'dressID', 'AvatarData': 'avatarID',
    'MaterialData': 'ID',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, default=REF)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--save', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.reference / 'packages'))
    import UnityPy

    source = args.reference / 'v29-excel.cab'
    tables = {}
    for obj in UnityPy.load(str(source)).objects:
        if obj.type.name == 'MonoBehaviour' and obj.peek_name() in KEYS:
            table = obj.read_typetree()
            tables[table['m_Name']] = (obj.path_id, table['itemList'])
    if set(tables) != set(KEYS):
        raise ValueError(f'Missing growth tables: {set(KEYS) - tables.keys()}')

    fixture = Path(__file__).with_name('fixtures') / 'p9_growth_catalog.json'
    growth = json.loads(fixture.read_bytes())['records']
    for name, selected in growth.items():
        key = KEYS[name]
        indexed = {}
        for row in tables[name][1]:
            indexed.setdefault(row[key], []).append(row)
        for row in selected:
            if not any(all(candidate.get(field) == value for field, value in row.items())
                       for candidate in indexed.get(row[key], ())):
                raise ValueError(f'Fixture differs from CN table {name} ID {row[key]}')

    levels = {row['ID']: row for row in growth['AvatarArtifactLevel']}
    runes = {row['affixID'] for row in growth['AffixList']}
    materials = {row['ID'] for row in tables['MaterialData'][1]}
    dress_id = growth['RewardData'][0]['RewardItem1ID']
    dress = next(row for row in tables['DressData'][1] if row['dressID'] == dress_id)
    avatar = next(row for row in tables['AvatarData'][1] if row['avatarID'] == 203)
    if avatar['ArtifactID'] != 203 or 203 not in dress['avatarIDList']:
        raise ValueError('Invalid Artifact or reward owner')
    if any(entry['ItemID'] not in materials for level in levels.values()
           for entry in level['UnlockMaterial']):
        raise ValueError('Invalid Artifact materials')
    if args.save:
        state = json.loads(args.save.read_bytes())
        for row in state['avatars']:
            artifact = row.get('artifact')
            if artifact is not None and (row['id'] != 203 or artifact['id'] != 203
                                         or 20300 + artifact['level'] not in levels
                                         or type(artifact['switch_on']) is not bool):
                raise ValueError('Invalid saved Artifact')
        for row in state['stigmata']:
            for rune in (*row.get('rune_list', ()), *row.get('wait_select_rune_list', ())):
                if rune['rune_id'] not in runes or not 0 <= rune['strength_percent'] <= 100:
                    raise ValueError('Invalid saved stigmata affix')
    evidence = {
        'source': str(source), 'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'tables': {name: {'path_id': path_id, 'rows': len(rows),
                          'matched_fixture_rows': len(growth.get(name, ()))}
                   for name, (path_id, rows) in tables.items()},
        'reward_dress_id': dress_id, 'artifact_id': avatar['ArtifactID'],
    }
    if args.save:
        evidence['save_sha256'] = hashlib.sha256(args.save.read_bytes()).hexdigest()
    args.output.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    print(f'Validated {len(tables)} CN growth tables and fixture projections')
