"""Validate the four local supply displays against the CN 2.9 reference tables."""
import argparse
import hashlib
import json
import sys
import dev_paths29
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--reference', type=Path, default=dev_paths29.REFERENCE)
args = parser.parse_args()
sys.path.insert(0, str(args.reference / 'packages'))
import UnityPy

source = args.reference / 'v29-excel.cab'
pools = json.loads((Path(__file__).parent / 'fixtures/gacha_pools.json').read_text(encoding='utf8'))
tables = {}
for obj in UnityPy.load(str(source)).objects:
    if obj.type.name == 'MonoBehaviour' and obj.peek_name() in {'AvatarData', 'AvatarStarData', 'WeaponData', 'StigmataData', 'MaterialData', 'ShopGoodsData'}:
        tables[obj.peek_name()] = obj.read_typetree()['itemList']
assert len(tables) == 6
by_id = lambda table: {r['ID']: r for r in tables[table]}
mapping = json.loads((Path(__file__).parent / 'fixtures/gacha_avatars.json').read_text(encoding='utf8'))['avatars']
assert len(mapping) == len(tables['AvatarData'])
for entry in mapping:
    row = next(r for r in tables['AvatarData'] if r['avatarID'] == entry['avatar'])
    assert (entry['card'],entry['fragment'],entry['weapon'],entry['star']) == (row['avatarCardID'],row['avatarFragmentID'],row['initialWeapon'],row['unlockStar'])
    assert entry['weapon'] in by_id('WeaponData')
    assert entry['recount'] == {str(r['star']):r['recountFragment'] for r in tables['AvatarStarData'] if r['avatarID']==entry['avatar']}
cards={r['card'] for r in mapping}; fragments={r['fragment'] for r in mapping}
ids={'material':set(by_id('MaterialData')),'weapon':set(by_id('WeaponData')),'stigmata':set(by_id('StigmataData')),'avatar_card':cards,'avatar_fragment':fragments}
catalog=json.loads((Path(__file__).parent/'fixtures/p1_catalog.json').read_text(encoding='utf8'))['records']
catalog_ids={name:{r[key] for r in catalog[name]} for name,key in (('AvatarData','avatarID'),('WeaponData','ID'),('StigmataData','ID'))}
assert {r['avatar'] for r in mapping} <= catalog_ids['AvatarData']
assert {r['weapon'] for r in mapping} <= catalog_ids['WeaponData']
from modules29 import supply_rotation as rotation
growth=json.loads((Path(__file__).parent/'fixtures/growth_catalog.json').read_text(encoding='utf8'))['records']
for table in ('WeaponData','StigmataData'):
    catalog_ids[table].update(r['ID'] for r in growth[table])
assert pools == rotation.pools({})
all_rotations=[rotation.configure(ch,key) for key in rotation.THEMES
               for ch in (('5',) if key.startswith('E') else ('3','7','12'))]
for pool in [*pools.values(), *all_rotations]:
    for item in [*pool['rewards'],*pool['guarantee'], *([pool['bonus']] if pool.get('bonus') else [])]:
        assert item['id'] in ids[item['kind']], item
        assert isinstance(item.get('weight',1),int) and item.get('weight',1)>0, item
        table={'weapon':'WeaponData','stigmata':'StigmataData'}.get(item['kind'])
        if table: assert item['id'] in catalog_ids[table],item
for pool in (pools['2'],pools['3'],*all_rotations):
    for item in pool['guarantee']:
        if item['kind'] in ('weapon','stigmata'):
            table='WeaponData' if item['kind']=='weapon' else 'StigmataData'
            assert by_id(table)[item['id']]['rarity']==4, item
a = next(r for r in tables['AvatarData'] if r['avatarID'] == pools['5']['up_avatars'][0])
assert (a['avatarCardID'], a['avatarFragmentID'], a['initialWeapon'], a['unlockStar']) == (60704, 10704, 20881, 3)
w = by_id('WeaponData')[pools['3']['up_weapons'][0]]
assert (w['ID'], w['rarity'], w['baseType'], w['displayTitle']) == (20951, 4, 7, 'WeaponName_10194')
for sid, suffix in zip(pools['3']['up_stigmata'], ('1', '2', '3')):
    s = by_id('StigmataData')[sid]
    assert s['rarity'] == 4 and s['displayTitle'] == 'StigmataName_11095' + suffix
for typ, mid in [('2',1101), ('3',1102), ('5',1103)]:
    assert pools[typ]['ticket'] == mid and mid in by_id('MaterialData')
for typ, gid in [('2',35311), ('3',35312)]:
    g = by_id('ShopGoodsData')[gid]
    assert (g['ItemID'],g['ItemNum'],g['HCoinCost']) == (pools[typ]['ticket'],1,pools[typ]['cost'])
raw = source.read_bytes()
for key, text in [('Avatar_Name_704','苍骑士·月魂'), ('WeaponName_10194','恒霜之斯卡蒂'), ('StigmataName_110951','罗伯特·皮里(上)'), ('StigmataName_110952','罗伯特·皮里(中)'), ('StigmataName_110953','罗伯特·皮里(下)')]:
    # UnityPy on this host loses Chinese text, so validate the UTF-8 bytes in the source CAB.
    start = 0
    while True:
        start = raw.find(key.encode(), start)
        assert start >= 0, key
        if text.encode() in raw[start:start+128]:
            break
        start += len(key)
print('Validated CN 2.9 IDs, rarity, tickets and shop prices; CAB SHA256:', hashlib.sha256(raw).hexdigest())
print('Local policy: rates, friend cost, 1103 crystal substitution, active dates and pity rules.')
