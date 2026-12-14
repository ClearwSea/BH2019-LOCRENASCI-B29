"""Verify the peripheral fixture against the read-only CN 2.9 CAB."""
import argparse
import hashlib
import json
import dev_paths29
from pathlib import Path
import sys

REFERENCES = {
    'missions': ('MissionData', ('id',)),
    'daily': ('DutyDailyData', ('dutyId',)),
    'weekly': ('DutyWeeklyData', ('dutyId',)),
    'signin': ('SignInRewardData', ('Month', 'day')),
    'rewards': ('RewardData', ('RewardID',)),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference', type=Path,
                        default=dev_paths29.REFERENCE)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.reference / 'packages'))
    import UnityPy
    from modules29.daily import reward_spec

    fixture_path = Path(__file__).with_name('fixtures') / 'daily_catalog.json'
    fixture = json.loads(fixture_path.read_text(encoding='utf8'))
    source = args.reference / 'v29-excel.cab'
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != fixture['sha256']:
        raise ValueError('Daily fixture source hash differs')
    item_tables = ('MaterialData', 'WeaponData', 'StigmataData', 'AvatarData')
    needed = {name for name, _ in REFERENCES.values()} | set(item_tables)
    tables = {}
    for obj in UnityPy.load(str(source)).objects:
        if obj.type.name == 'MonoBehaviour' and obj.peek_name() in needed:
            table = obj.read_typetree()
            tables[table['m_Name']] = (obj.path_id, table['itemList'])
    if not needed <= tables.keys():
        raise ValueError(f'Missing tables: {needed - tables.keys()}')

    def index(rows, columns):
        return {tuple(row[column] for column in columns): row for row in rows}

    result = {}
    for key, (table, columns) in REFERENCES.items():
        path_id, rows = tables[table]
        reference = index(rows, columns)
        for expected in fixture[key]:
            identity = tuple(expected[name] for name in columns)
            actual = reference.get(identity)
            if actual is None or any(actual.get(name) != value for name, value in expected.items()):
                raise ValueError(f'{table} row {identity!r} differs from fixture')
        result[table] = {'path_id': path_id, 'validated': len(fixture[key])}

    rewards = {r['RewardID'] for r in fixture['rewards']}
    links = {r['rewardId'] for key in ('missions', 'daily', 'weekly') for r in fixture[key]}
    links.update(r['rewardItemID'] for r in fixture['signin'])
    if not links <= rewards:
        raise ValueError(f'Missing linked rewards: {links - rewards}')
    table_by_kind = {'material': 'MaterialData', 'weapon': 'WeaponData', 'stigmata': 'StigmataData'}
    ids = {kind: {row['ID'] for row in tables[name][1]} for kind, name in table_by_kind.items()}
    # Avatar card/fragment IDs, thresholds and starter equipment have separate --gacha evidence.
    grant_ids = set()
    for reward in fixture['rewards']:
        for item in reward_spec(reward).get('items', []):
            kind, identity = item['kind'], item['id']
            if kind in ids and identity not in ids[kind]:
                raise ValueError(f'Missing reward {kind} {identity}')
            grant_ids.add((kind, identity))
    data = {'source_sha256': digest, 'tables': result, 'reward_ids': sorted(rewards),
            'grant_ids': sorted(grant_ids)}
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print('Validated CN 2.9 peripherals:', ', '.join(f"{key}={v['validated']}" for key, v in result.items()))


if __name__ == '__main__':
    main()
