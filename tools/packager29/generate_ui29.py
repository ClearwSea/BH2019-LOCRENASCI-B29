"""Generate an explicitly incomplete CN 2.9 UI catalog from local source tables.

No 1.9 catalog is used as an input. See the generated build-status.json for
unresolved filtering, recommendations, missing artwork and stage references.
"""
import argparse
import ast
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from table29 import evolution_chains, read_tables

TABLES = {'TextMap', 'AvatarData', 'AvatarSkillData', 'AvatarSubSkillData',
          'WeaponData', 'StigmataData', 'MaterialData', 'DressData',
          'ChapterData', 'StageData_Main', 'StageData_Story', 'ExtraStoryChapter',
          'ExtraStoryArea', 'ExtraStoryAct', 'ExtraStoryLine', 'PlayerLevelData', 'AvatarLevelData',
          'AvatarStarData', 'EquipmentLevelData', 'WorldMap', 'RecommendEquip', 'NewbieEquipAdv',
          'EquipFragData', 'EquipForgeData',
          'CabinList', 'CabinLevelData', 'CabinExtendGradeData', 'OpenWorldCycleData', 'OpenWorldStoryData'}
BAD_NAME = re.compile(r'test|npc|测试|占位|真影|\ufffd', re.I)

# Local adaptations: 2.9 weapon selections with 2.4 reference stigmata sets.
# They are not claimed to be an official historical recommendation.
LOCAL_SUPERIOR = {
    113: (20871, 30563, 30567, 30143), 114: (20033, 30037, 30090, 30213),
    411: (20153, 30314, 30330, 30334), 412: (20566, 30326, 30098, 30250),
    702: (20961, 30314, 30330, 30334), 703: (20941, 30326, 30098, 30250),
    704: (20951, 30326, 30098, 30250),
}
STARTER_STIGMATA = (30001, 30054, 30107)


def usable_name(name):
    return bool(name and name.strip() and not BAD_NAME.search(name))


def read_reference_loadouts(path):
    module = ast.parse(path.read_text(encoding='utf8'))
    values = [ast.literal_eval(node.value) for node in module.body
              if isinstance(node, ast.Assign) and any(isinstance(x, ast.Name) and x.id == 'SUPERIOR_LOADOUTS' for x in node.targets)]
    if len(values) != 1 or not isinstance(values[0], dict):
        raise ValueError('expected one literal SUPERIOR_LOADOUTS mapping')
    return values[0]


def generate(tables, expected, superior_reference=None):
    translations = tables['TextMap']
    text = lambda key: translations.get(str(key), '')
    issues = {'excludedGear': [], 'missingStageReferences': [], 'emptyExtraChapters': [],
              'invalidMaterialPackItems': [], 'invalidIconPaths': [],
              'missingTranslations': [], 'rejectedRecommendations': [], 'recommendations': 'incomplete'}
    issues['recommendEquipTable'] = {'rowCount': len(tables['RecommendEquip']),
        'groupAdvsIDs': sorted({r['GroupAdvsID'] for r in tables['RecommendEquip']}),
        'note': 'partial historical group coverage; not used as an official full-loadout source'}
    prototype = {'catalog': [], 'valkyries': [], 'avatars': {}, 'skills': {},
                 'gearRoots': {}, 'gearForms': {}, 'extra': [], 'chapterCovers': {},
                 'images': {}, 'captainCaps': {}, 'gmMaterialPacks': [],
                 'awakeningPairs': [], 'equipmentExp': {}, 'cabins': {},
                 'shop': {'slots': [], 'choices': {}},
                 '_buildStatus': 'INCOMPLETE: recommendations, filtering and artwork require verification'}
    story = {'chapters': [], 'stages': [], 'story': [], '_buildStatus': prototype['_buildStatus']}
    ids = [r['avatarID'] for r in tables['AvatarData']]
    if len(ids) != 39 or len(set(ids)) != 39 or set(ids) != set(expected):
        raise ValueError('AvatarData differs from gacha fixture')
    class_names = {}
    for row in tables['AvatarData']:
        if row['classID'] != row['roleID']:
            continue
        given, family = text(row['firstName']), text(row['lastName'])
        label = family + given if len(given) == 1 else given
        if not usable_name(label):
            raise ValueError(f"missing character family name for class {row['classID']}")
        existing = class_names.setdefault(row['classID'], label)
        if existing != label:
            raise ValueError(f"ambiguous character family {row['classID']}")
    icons = defaultdict(set)
    for row in tables['AvatarStarData']:
        icons[row['avatarID']].add(row['iconPath'])
    for row in tables['EquipmentLevelData']:
        key = str(row['level'])
        if key in prototype['equipmentExp']:
            raise ValueError('duplicate EquipmentLevelData level')
        prototype['equipmentExp'][key] = row['Type1']
    skills = {r['skillId']: r for r in tables['AvatarSkillData']}
    subs = defaultdict(list)
    for sub in tables['AvatarSubSkillData']:
        subs[sub['skillId']].append(sub)
    for row in tables['AvatarData']:
        aid = row['avatarID']
        name = text(row['fullName'])
        if not usable_name(name):
            raise ValueError(f'invalid avatar name {aid}')
        if row['classID'] not in class_names or len(icons[aid]) != 1 or not next(iter(icons[aid])):
            raise ValueError(f'missing or ambiguous avatar family/icon: {aid}')
        prototype['valkyries'].append({'id': aid, 'name': name, 'group': class_names[row['classID']], 'adv': {}, 'advIds': {}})
        prototype['avatars'][str(aid)] = {'iconPath': next(iter(icons[aid])),
            'weaponBaseTypes': row['weaponBaseTypeList'], 'initialWeapon': row['initialWeapon'],
            'unlockStar': row['unlockStar']}
        if row['baseAvatarID']:
            if row['baseAvatarID'] not in ids:
                raise ValueError(f'missing awakening base avatar for {aid}')
            prototype['awakeningPairs'].append([row['baseAvatarID'], aid])
        entries = []
        for sid in row['skillList']:
            skill = skills.get(sid)
            if not skill:
                issues['missingTranslations'].append(f'AvatarSkillData:{sid}')
                continue
            entries.append({'id': sid, 'name': text(skill['name']), 'subs': [
                {'id': sub['avatarSubSkillId'], 'name': text(sub['name']), 'max': sub['maxLv']}
                for sub in subs[sid]]})
        prototype['skills'][str(aid)] = entries
    obtainable = {row['equipment'] for row in tables['EquipFragData']}
    obtainable.update(row['TargetId'] for row in tables['EquipForgeData'])
    for table, category in (('WeaponData', '武器'), ('StigmataData', '圣痕')):
        chains = evolution_chains(tables[table])
        names = Counter(text(chain[0]['displayTitle']) for chain in chains)
        obtains = defaultdict(list)
        for chain in chains:
            if any(row['ID'] in obtainable for row in chain):
                obtains[text(chain[0]['displayTitle'])].append(chain[0]['ID'])
        for chain in chains:
            root = chain[0]
            name = text(root['displayTitle'])
            if (table == 'WeaponData' and name.startswith('EX') and root['iconPath'] == '0'
                    and all(r['cost'] == 0 for r in chain)):
                issues['excludedGear'].append({'table': table, 'id': root['ID'], 'name': name,
                    'reason': 'provisional exclusion: EX weapon with no icon path and zero cost across chain'})
                continue
            if not usable_name(name) or any(r.get('isDeprecated') for r in chain):
                issues['excludedGear'].append({'table': table, 'id': root['ID'], 'name': name,
                    'reason': 'invalid or deprecated name'})
                continue
            if names[name] > 1 and obtains[name] != [root['ID']]:
                issues['excludedGear'].append({'table': table, 'id': root['ID'], 'name': name,
                    'reason': 'duplicate name without a uniquely evidenced obtainment chain for this root',
                    'obtainableRoots': obtains[name]})
                continue
            forms = []
            for row in chain:
                form = {'id': row['ID'], 'star': row['rarity'], 'maxLv': row['maxLv'],
                        'cost': row['cost'], 'weight': row['cost'], 'baseType': row['baseType']}
                if table == 'WeaponData':
                    form['weaponType'] = row['weaponType']
                else:
                    form['slot'] = row['baseType']
                forms.append(form)
                prototype['gearRoots'][str(row['ID'])] = root['ID']
            prototype['gearForms'][str(root['ID'])] = forms
            item = {'id': root['ID'], 'name': name, 'cat': category, 'gear': True,
                    'limit': 1, 'baseType': root['baseType'], 'cost': root['cost'],
                    'weight': root['cost'], 'stars': root['rarity'],
                    'maxStars': chain[-1]['rarity'], 'initialLevel': root['maxLv'],
                    'maxLevel': chain[-1]['maxLv'], 'initialExpType': root['expType'],
                    'maxExpType': chain[-1]['expType'], 'maxForm': chain[-1]['ID'],
                    'iconPath': root['iconPath']}
            item.update({'weaponType': root['weaponType']} if table == 'WeaponData'
                        else {'slot': root['baseType']})
            prototype['catalog'].append(item)
    for row in tables['MaterialData']:
        name = text(row['displayTitle'])
        if usable_name(name):
            prototype['catalog'].append({'id': row['ID'], 'name': name, 'cat': '材料',
                'gear': False, 'limit': row['quantityLimit'], 'iconPath': row['iconPath'],
                'itemType': row['ItemType']})
        else:
            issues['missingTranslations'].append(f"MaterialData:{row['ID']}")
    for row in tables['DressData']:
        name = text(row['name'])
        if usable_name(name) and row['show']:
            prototype['catalog'].append({'id': row['dressID'], 'name': name, 'cat': '服装',
                'costumeName': name, 'gear': False, 'limit': 1, 'iconPath': row['iconPath'], 'avatarIDs': row['avatarIDList']})
    all_ids = [r['id'] for r in prototype['catalog']]
    if len(all_ids) != len(set(all_ids)):
        raise ValueError('duplicate catalog IDs across item tables')
    items = {r['id']: r for r in prototype['catalog'] if r['gear']}
    avatar_rows = {r['avatarID']: r for r in tables['AvatarData']}
    native_adv = {r['equipAdvID']: r for r in tables['NewbieEquipAdv']}
    expected_adv = {aid * 10 + tier for aid in avatar_rows for tier in (1, 2)}
    if len(native_adv) != len(tables['NewbieEquipAdv']) or set(native_adv) != expected_adv:
        raise ValueError('NewbieEquipAdv IDs differ from avatar roster and two tiers')
    levels = sorted(tables['AvatarLevelData'], key=lambda r: r['level'])
    max_cost = next(r['cost'] for r in levels if r['level'] == 80)
    for avatar in prototype['valkyries']:
        aid = avatar['id']
        fallbacks = {'newbie': (avatar_rows[aid]['initialWeapon'], *STARTER_STIGMATA),
                     'superior': (superior_reference or {}).get(aid, LOCAL_SUPERIOR.get(aid))}
        avatar['recommendationEvidence'] = {}
        for tier, number in (('newbie', 1), ('superior', 2)):
          row = native_adv[aid * 10 + number]
          native_ids = tuple(row[k] for k in ('weaponAdvID', 'stigmataAdv1ID', 'stigmataAdv2ID', 'stigmataAdv3ID'))
          candidates = [(native_ids, 'CN29_NewbieEquipAdv'), (fallbacks[tier],
                         'local_starter' if tier == 'newbie' else
                         'local_2.9_adaptation_of_2.4' if aid in LOCAL_SUPERIOR else '2.4_reference')]
          for reference, provenance in candidates:
            if reference is None:
                issues['rejectedRecommendations'].append({'avatar': aid, 'tier': tier, 'source': provenance, 'reason': 'no reference'})
                continue
            roots = [prototype['gearRoots'].get(str(i)) for i in reference]
            metas = [items.get(i) for i in roots]
            if (len(roots) != 4 or any(x is None for x in metas)
                    or metas[0]['cat'] != '武器'
                    or metas[0]['baseType'] not in avatar_rows[aid]['weaponBaseTypeList']
                    or any(metas[i]['cat'] != '圣痕' or metas[i]['baseType'] != i for i in (1, 2, 3))):
                issues['rejectedRecommendations'].append({'avatar': aid, 'tier': tier, 'source': provenance, 'sourceIds': list(reference), 'reason': 'type or missing catalog root'})
                continue
            forms = [prototype['gearForms'][str(i)] for i in roots]
            initial_cost = sum(f[0]['cost'] for f in forms)
            max_form_cost = sum(f[-1]['cost'] for f in forms)
            initial_level = next((r['level'] for r in levels if r['cost'] >= initial_cost), None)
            max_level = next((r['level'] for r in levels if r['cost'] >= max_form_cost), None)
            if initial_level is None or max_level is None or max_form_cost > max_cost:
                issues['rejectedRecommendations'].append({'avatar': aid, 'tier': tier, 'source': provenance, 'sourceIds': list(reference), 'reason': 'weight exceeds required limit'})
                continue
            slots = ('weapon', 'st1', 'st2', 'st3')
            avatar['adv'][tier] = dict(zip(slots, (m['name'] for m in metas)))
            avatar['advIds'][tier] = dict(zip(slots, roots))
            avatar['recommendationEvidence'][tier] = {
                'source': provenance, 'equipAdvID': row['equipAdvID'],
                'sourceIds': list(reference), 'initialCost': initial_cost, 'maxCost': max_form_cost,
                'initialMinAvatarLevel': initial_level, 'maxMinAvatarLevel': max_level}
            break
    issues['recommendations'] = 'CN 2.9 NewbieEquipAdv first; each fallback explicitly recorded; tier labels are local mapping'
    for row in tables['PlayerLevelData']:
        prototype['captainCaps'][str(row['level'])] = row['avatarLevelLimit']
    world = {r['ID']: r for r in tables['WorldMap']}
    if world[7]['FeatureType'] != 3 or world[8]['FeatureType'] != 5:
        raise ValueError('unexpected WorldMap abyss/arena types')
    prototype['gmUnlockLevels'] = {'abyss': world[7]['UnlockLevel'], 'arena': world[8]['UnlockLevel']}
    cabin_names = {r['ID']: r for r in tables['CabinList']}
    for cabin_id in (3, 4, 5):
        grade_rows = [r for r in tables['CabinExtendGradeData']
                      if r['cabinType'] == cabin_id and r['extendGrade'] == 1]
        if len(grade_rows) != 1 or cabin_id not in cabin_names:
            raise ValueError(f'missing or ambiguous supported cabin grade: {cabin_id}')
        cap = grade_rows[0]['cabinLevelMax']
        level_rows = [r for r in tables['CabinLevelData'] if r['cabinType'] == cabin_id and r['level'] <= cap]
        levels_map = {str(r['level']): r['playerLevelNeed'] for r in level_rows}
        name = text(cabin_names[cabin_id]['name'])
        if not name or len(levels_map) != cap or set(levels_map) != {str(i) for i in range(1, cap + 1)}:
            raise ValueError(f'incomplete supported cabin levels/name: {cabin_id}')
        prototype['cabins'][str(cabin_id)] = {'name': name, 'levels': levels_map,
                                                'grades': {'1': cap}, 'tech': []}
    cycles = [r for r in tables['OpenWorldCycleData'] if r['cycleMap'] == 1 and r['cycle'] in (1, 2, 3, 4)]
    if {r['cycle'] for r in cycles} != {1, 2, 3, 4}:
        raise ValueError('missing Sakura cycle rows')
    prototype['openWorldMetadata'] = {'mapId': 1, 'writeEnabled': False,
        'cycles': [{'id': r['cycle'], 'name': text(r['CycleName']), 'requiredLevel': r['level'],
                    'prerequisiteStory': r['needstory'], 'endStory': r['endstory'],
                    'coverPath': r['EntranceImg2']} for r in cycles],
        'stories': [{'id': r['StoryID'], 'cycle': r['Cycle'], 'name': text(r['Name']),
                     'target': text(r['Target']), 'preStory': r['PreStory']}
                    for r in tables['OpenWorldStoryData'] if r['StoryMap'] == 1 and r['Cycle'] in (1, 2, 3, 4)]}
    material_rows = {r['ID']: r for r in tables['MaterialData']}
    groups = [
        ('training', '养成通用包', [(i, 500) for i in list(range(1001, 1009)) + list(range(3000, 3009))]
         + [(i, 200) for i in list(range(4001, 4013)) + [5005]]),
        ('stigmata', '圣痕培养包', [(i, 100) for i in [8001, 8002, 8003, 8101, 8102]
         + list(range(8201, 8209)) + list(range(8301, 8305))]),
        ('tickets', '补给卡包', [(i, 100) for i in [1101, 1102, 1103, 1105]])]
    for group_id, name, entries in groups:
        items = []
        for mid, quantity in entries:
            row = material_rows.get(mid)
            if row is None or not 0 < quantity <= row['quantityLimit']:
                issues['invalidMaterialPackItems'].append({'pack': group_id, 'id': mid, 'num': quantity})
            else:
                items.append({'id': mid, 'num': quantity})
        prototype['gmMaterialPacks'].append({'id': group_id, 'name': name, 'items': items})
    chapters = {r['chapterId']: r for r in tables['ChapterData']}
    for row in tables['ChapterData']:
        story['chapters'].append({'id': row['chapterId'], 'name': text(row['title']),
                                  'coverPath': row['coverPicture']})
    stages = {r['levelId']: r for r in tables['StageData_Main']}
    if len(stages) != len(tables['StageData_Main']):
        raise ValueError('duplicate stage IDs')
    for row in tables['StageData_Main']:
        if row['chapterId'] in chapters:
            story['stages'].append({'id': row['levelId'], 'chapter': row['chapterId'],
                                    'difficulty': row['difficulty'], 'name': text(row['name'])})
    for row in tables['StageData_Story']:
        story['story'].append({'id': row['StoryID'], 'name': text(row['Name']),
                               'target': text(row['Target'])})
    areas = {r['areaId']: r for r in tables['ExtraStoryArea']}
    lines_by_chapter = {}
    old_names = defaultdict(list)
    for chapter in tables['ExtraStoryChapter']:
        if chapter['chapterId'] < 100:
            old_names[chapter['nameTextId']].append(chapter['chapterId'])
    story['extraStoryLines'] = []
    for line in tables['ExtraStoryLine']:
        mapped = {'id': line['storyLineId'], 'storyChapterId': line['storyChapterId'],
                  'challengeChapterId': line['challengeChapterId'], 'nameTextId': line['storyLineName'],
                  'name': text(line['storyLineName']), 'cgIds': line['CGGroup'],
                  'sharedNameLegacyChapterIds': old_names[line['storyLineName']]}
        story['extraStoryLines'].append(mapped)
        for kind, key in (('story', 'storyChapterId'), ('challenge', 'challengeChapterId')):
            cid = line[key]
            if cid in lines_by_chapter:
                raise ValueError(f'duplicate ExtraStoryLine chapter {cid}')
            lines_by_chapter[cid] = (mapped['id'], kind)
    acts = defaultdict(list)
    for row in tables['ExtraStoryAct']:
        area = areas.get(row['areaId'])
        if area:
            acts[area['chapterId']].append(row)
        else:
            issues['missingStageReferences'].append(f"area:{row['areaId']}")
    legacy = set(range(1, 12))
    issues['legacyExtraEvidence'] = [
        {'chapterId': r['chapterId'], 'areaIds': sorted(a['areaId'] for a in tables['ExtraStoryArea'] if a['chapterId'] == r['chapterId']),
         'actCount': len(acts[r['chapterId']]), 'coverPath': r['entryPicPath'], 'decision': 'CLOSED'}
        for r in tables['ExtraStoryChapter'] if r['chapterId'] in legacy]
    if any(r['actCount'] for r in issues['legacyExtraEvidence']):
        raise ValueError('legacy chapter evidence changed')
    for row in tables['ExtraStoryChapter']:
        if row['chapterId'] in legacy:
            continue
        result = {'id': row['chapterId'], 'name': text(row['nameTextId']),
                  'coverPath': row['entryPicPath'], 'stages': []}
        if row['chapterId'] in lines_by_chapter:
            result['lineId'], result['lineRole'] = lines_by_chapter[row['chapterId']]
        seen = set()
        for act in acts[row['chapterId']]:
            for sid in act['stageIdList']:
                if sid in seen:
                    continue
                seen.add(sid)
                source = stages.get(sid)
                if source is None:
                    issues['missingStageReferences'].append(f'stage:{sid}')
                    continue
                result['stages'].append({'id': sid, 'name': text(source['name'])})
        prototype['extra'].append(result)
        if not result['stages']:
            issues['emptyExtraChapters'].append(row['chapterId'])
    issues['consumerSchema'] = {
        'gmRequiredMissing': [key for key in ('catalog', 'valkyries', 'shop', 'gmMaterialPacks', 'images', 'avatars', 'gearRoots', 'gmUnlockLevels') if key not in prototype],
        'editorOptionalMissing': [key for key in ('heartAffection', 'cabins', 'sakuraMain', 'sakuraEntryCovers') if key not in prototype],
        'note': 'shop is an explicitly requested empty placeholder; cabin grade 1 only; '
                'openWorldMetadata is read-only and not consumed by the current UI'}
    return prototype, story, issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cab', type=Path, required=True)
    parser.add_argument('--unitypy-path', type=Path, required=True)
    parser.add_argument('--requests', type=Path, required=True,
                        help='write exact SpriteOutput paths for independent artwork extractor')
    parser.add_argument('--fixture', type=Path, default=Path(__file__).resolve().parents[2] / 'server29/fixtures/gacha_avatars.json')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--reference-presets', type=Path,
                        help='optional 2.4 presets_gm.py; literal recommendations are revalidated against 2.9')
    args = parser.parse_args()
    sys.path.insert(0, str(args.unitypy_path))
    expected = [r['avatar'] for r in json.loads(args.fixture.read_text(encoding='utf8'))['avatars']]
    presets = read_reference_loadouts(args.reference_presets) if args.reference_presets else {}
    prototype, story, issues = generate(read_tables(args.cab, TABLES), expected, presets)
    args.output.mkdir(parents=True, exist_ok=True)
    raw_requests = ({row['iconPath'] for row in prototype['catalog'] if row.get('iconPath')}
                      | {row['iconPath'] for row in prototype['avatars'].values()}
                      | {row['coverPath'] for row in prototype['extra'] if row.get('coverPath')}
                      | {row['coverPath'] for row in story['chapters'] if row.get('coverPath')})
    requests = sorted(p for p in raw_requests if len(p.split('/')) >= 3)
    issues['invalidIconPaths'] = sorted(raw_requests - set(requests))
    args.requests.parent.mkdir(parents=True, exist_ok=True)
    args.requests.write_text(json.dumps(requests, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    issues['artwork'] = 'pending independent extractor; paths in requests file'
    for name, value in (('prototype-data.json', prototype), ('story-data.json', story)):
        (args.output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(issues, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
    print(f"avatars={len(prototype['valkyries'])} catalog={len(prototype['catalog'])} "
          f"main_stages={len(story['stages'])} extra={len(prototype['extra'])} "
          f"artwork_requests={len(requests)}")


if __name__ == '__main__':
    main()

