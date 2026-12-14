"""Verify house, room, cabin and dorm avatar IDs against CN 2.9."""
import argparse
import json
from pathlib import Path
import sys

from validate_lv80 import REF


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path, default=REF)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--save', type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.reference / 'packages'))
    import UnityPy
    from modules29.home import DATA

    names = {'CabinList', 'CabinLevelData', 'CabinCollectCabinData', 'DormitoryHouseData',
             'DormitoryRoomData', 'DormitoryFacilityData', 'DormitoryFacilityLevelData',
             'DormitoryAvatarConfig', 'AvatarData', 'AvatarMemoirData',
             'TutorialData', 'RewardData', 'MaterialData'}
    tables = {}
    for obj in UnityPy.load(str(args.reference / 'v29-excel.cab')).objects:
        if obj.type.name == 'MonoBehaviour' and obj.peek_name() in names:
            table = obj.read_typetree()
            tables[table['m_Name']] = table['itemList']
    if set(tables) != names:
        raise ValueError(f'Missing CN tables: {names - tables.keys()}')
    house = next(r for r in tables['DormitoryHouseData'] if r['HouseID'] == DATA['house_id'])
    rooms = house['InitialRoomList']
    cabin = next(r for r in tables['CabinCollectCabinData'] if r['level'] == 1)
    tutorial = next(r for r in tables['TutorialData'] if r['id'] == DATA['guide']['id'])
    if tutorial['triggerUIContextName'] != 'CabinOverviewPageContext':
        raise ValueError('Tutorial is outside Island cabin UI')
    reward = next(r for r in tables['RewardData'] if r['RewardID'] == tutorial['Reward'])
    upgrade = next(r for r in tables['CabinLevelData'] if r['cabinType'] == 1 and r['level'] == 2)
    if not any(r['ID'] == reward['RewardItem1ID'] for r in tables['MaterialData']):
        raise ValueError('Unknown Island tutorial reward item')
    available_facilities = {r['FacilityType'] for r in tables['DormitoryFacilityData']
                            if r['HouseID'] == house['HouseID']}
    facilities = DATA['facility_types']
    if len(facilities) != len(set(facilities)) or not set(facilities) <= available_facilities:
        raise ValueError('Invalid initial facility selection')
    expected = {
        'rooms': rooms,
        'room_limits': {str(r['RoomID']): r['AvatarLimit'] for r in tables['DormitoryRoomData']
                        if r['RoomID'] in rooms},
        'cabin_types': [r['ID'] for r in tables['CabinList']],
        'facility_types': facilities,
        'power_limit': sum(r['EnergyLimitBonus'] for r in tables['DormitoryFacilityLevelData']
                           if r['FacilityType'] in facilities and r['FacilityLevel'] == 1),
        'avatars': sorted({r['avatarID'] for r in tables['AvatarData']}
                          & {r['AvatarID'] for r in tables['DormitoryAvatarConfig']}),
        'initial_avatars': sorted(r['AvatarID'] for r in tables['AvatarMemoirData'] if r['InitialUnlock']),
        'collect': {'level': 1, 'scoin_per_hour': cabin['scoinGrowthBase'],
                    'interval_seconds': cabin['minIntervalTime'], 'storage': cabin['scoinStorageBase']},
        'guide': {'id': tutorial['id'], 'reward_id': reward['RewardID'],
                  'scoin': reward['RewardSCoin'], 'material_id': reward['RewardItem1ID'],
                  'material_count': reward['RewardItem1Num']},
        'engine_upgrade': {'cabin_type': upgrade['cabinType'], 'level': upgrade['level'],
                           'player_level': upgrade['playerLevelNeed'], 'scoin': upgrade['scoinNeed'],
                           'material_id': upgrade['itemListNeed'][0]['itemMetaID'],
                           'material_count': upgrade['itemListNeed'][0]['itemNum'],
                           'duration_seconds': upgrade['upLevelTimeNeed']},
    }
    for name, value in expected.items():
        if DATA[name] != value:
            raise ValueError(f'CN home fixture differs: {name}: {value!r}')
    evidence = {**expected, 'house_id': house['HouseID']}
    if args.save:
        state = json.loads(args.save.read_text(encoding='utf8'))
        assignments = state.get('dormitory', {}).get('room_avatars', {})
        residents = [i for room in assignments.values() for i in room]
        allowed = ({r['id'] for r in state['avatars'] if r.get('star')}
                   | set(expected['initial_avatars'])) & set(expected['avatars'])
        if (len(set(residents)) != len(residents) or not set(residents) <= allowed
                or any(k not in expected['room_limits'] or len(v) > expected['room_limits'][k]
                       for k, v in assignments.items())):
            raise ValueError('Invalid dorm assignments')
        evidence['saved_assignments'] = assignments
    args.output.write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf8')
    print(f'Validated {len(names)} CN 2.9 home tables and {len(rooms)} rooms')
