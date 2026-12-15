"""Real-source checks and strict acceptance checks for the generated UI assets."""
import json
import os
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile

from table29 import read_tables

READY = all(os.environ.get(key) for key in ('BH29_EXCEL_CAB', 'BH29_UNITYPY_PATH', 'BH29_UI_ASSETS'))


@unittest.skipUnless(READY, 'set BH29_EXCEL_CAB, BH29_UNITYPY_PATH and BH29_UI_ASSETS')
class UI29Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.environ['BH29_UNITYPY_PATH'])
        cls.tables = read_tables(os.environ['BH29_EXCEL_CAB'], {
            'AvatarData', 'WeaponData', 'StigmataData', 'MaterialData',
            'ChapterData', 'StageData_Main', 'ExtraStoryChapter', 'ExtraStoryArea',
            'ExtraStoryAct', 'ExtraStoryLine', 'AvatarLevelData', 'NewbieEquipAdv',
            'AvatarStarData', 'EquipmentLevelData', 'WorldMap', 'TextMap',
            'CabinList', 'CabinLevelData', 'CabinExtendGradeData', 'OpenWorldCycleData', 'OpenWorldStoryData'})
        cls.out = Path(os.environ['BH29_UI_ASSETS'])
        cls.proto = json.loads((cls.out / 'prototype-data.json').read_text(encoding='utf8'))
        cls.story = json.loads((cls.out / 'story-data.json').read_text(encoding='utf8'))

    def test_avatars_and_gear_forms_match_source(self):
        avatars = self.proto['valkyries']
        fixture = Path(__file__).resolve().parents[2] / 'server29/fixtures/gacha_avatars.json'
        expected = {r['avatar'] for r in json.loads(fixture.read_text(encoding='utf8'))['avatars']}
        self.assertEqual(len(avatars), 39)
        self.assertEqual({r['id'] for r in avatars}, expected)
        source = {r['ID']: r for t in ('WeaponData', 'StigmataData') for r in self.tables[t]}
        for root, forms in self.proto['gearForms'].items():
            self.assertEqual(forms[0]['id'], int(root))
            for form in forms:
                row = source[form['id']]
                self.assertEqual(self.proto['gearRoots'][str(form['id'])], int(root))
                self.assertEqual((form['star'], form['maxLv'], form['cost'], form['baseType']),
                                 (row['rarity'], row['maxLv'], row['cost'], row['baseType']))
                self.assertEqual(form['weight'], row['cost'])
                if 'weaponType' in row:
                    self.assertEqual(form['weaponType'], row['weaponType'])
                else:
                    self.assertEqual(form['slot'], row['baseType'])
        gear = [r for r in self.proto['catalog'] if r['gear']]
        self.assertEqual(len({r['id'] for r in gear}), len(gear))
        self.assertTrue({26035, 26037, 26039}.isdisjoint({r['id'] for r in gear}))
        weapons = [r['name'] for r in gear if r['cat'] == '武器']
        self.assertEqual(len(weapons), len(set(weapons)))

    def test_avatar_filter_families_and_base_tables(self):
        rows = self.tables['AvatarData']
        translations = self.tables['TextMap']
        classes = {}
        for row in rows:
            if row['classID'] == row['roleID']:
                given, family = translations[row['firstName']], translations[row['lastName']]
                classes[row['classID']] = family + given if len(given) == 1 else given
        source = {r['avatarID']: r for r in rows}
        actual = self.proto['valkyries']
        self.assertEqual(set(classes.values()), {'琪亚娜', '芽衣', '布洛妮娅', '姬子', '德丽莎', '符华', '丽塔'})
        for row in actual:
            self.assertEqual(row['group'], classes[source[row['id']]['classID']])
        for family in classes.values():
            filtered = [r['id'] for r in actual if r['group'] == family]
            self.assertTrue(filtered)
            self.assertEqual(set(filtered), {r['avatarID'] for r in rows if classes[r['classID']] == family})
        self.assertEqual({tuple(x) for x in self.proto['awakeningPairs']},
                         {(r['baseAvatarID'], r['avatarID']) for r in rows if r['baseAvatarID']})
        stars = {}
        for row in self.tables['AvatarStarData']:
            stars.setdefault(row['avatarID'], set()).add(row['iconPath'])
        for row in actual:
            self.assertEqual(stars[row['id']], {self.proto['avatars'][str(row['id'])]['iconPath']})
        self.assertEqual(self.proto['equipmentExp'], {str(r['level']): r['Type1'] for r in self.tables['EquipmentLevelData']})
        world = {r['ID']: r for r in self.tables['WorldMap']}
        self.assertEqual(self.proto['gmUnlockLevels'], {'abyss': world[7]['UnlockLevel'], 'arena': world[8]['UnlockLevel']})
        for row in self.proto['catalog']:
            if row['cat'] == '服装':
                self.assertEqual(row['costumeName'], row['name'])

    def test_gm_required_prototype_keys(self):
        for key, typ in (('catalog', list), ('valkyries', list), ('shop', dict),
                         ('gmMaterialPacks', list), ('images', dict), ('avatars', dict),
                         ('gearRoots', dict), ('gmUnlockLevels', dict)):
            with self.subTest(key=key):
                self.assertIsInstance(self.proto.get(key), typ)
        if isinstance(self.proto.get('shop'), dict):
            self.assertIsInstance(self.proto['shop'].get('slots'), list)
            self.assertIsInstance(self.proto['shop'].get('choices'), dict)

    def test_cabin_supported_grade_and_readonly_openworld(self):
        cabins = self.proto['cabins']
        self.assertEqual(set(cabins), {'3', '4', '5'})
        names = {r['ID']: r['name'] for r in self.tables['CabinList']}
        for cid in (3, 4, 5):
            grade = next(r for r in self.tables['CabinExtendGradeData'] if r['cabinType'] == cid and r['extendGrade'] == 1)
            cap = grade['cabinLevelMax']
            actual = cabins[str(cid)]
            self.assertEqual(actual['name'], self.tables['TextMap'][names[cid]])
            self.assertEqual(actual['grades'], {'1': cap})
            self.assertEqual(actual['levels'], {str(r['level']): r['playerLevelNeed']
                for r in self.tables['CabinLevelData'] if r['cabinType'] == cid and r['level'] <= cap})
            self.assertEqual(actual['tech'], [])
        ow = self.proto['openWorldMetadata']
        self.assertFalse(ow['writeEnabled'])
        self.assertNotIn('sakuraMain', self.proto)
        self.assertEqual({r['id'] for r in ow['cycles']}, {1, 2, 3, 4})
        self.assertEqual({r['id'] for r in ow['stories']}, {r['StoryID'] for r in self.tables['OpenWorldStoryData']
            if r['StoryMap'] == 1 and r['Cycle'] in (1, 2, 3, 4)})
        self.assertEqual(self.proto['shop'], {'slots': [], 'choices': {}})

    def test_material_packs_and_main_story(self):
        materials = {r['ID']: r for r in self.tables['MaterialData']}
        for pack in self.proto['gmMaterialPacks']:
            self.assertTrue(pack['items'])
            for item in pack['items']:
                self.assertGreater(item['num'], 0)
                self.assertLessEqual(item['num'], materials[item['id']]['quantityLimit'])
        chapters = {r['chapterId'] for r in self.tables['ChapterData']}
        self.assertEqual({r['id'] for r in self.story['chapters']}, chapters)
        expected = {r['levelId'] for r in self.tables['StageData_Main'] if r['chapterId'] in chapters}
        self.assertEqual({r['id'] for r in self.story['stages']}, expected)
        areas = {r['areaId']: r['chapterId'] for r in self.tables['ExtraStoryArea']}
        chapter_ids = {r['chapterId'] for r in self.tables['ExtraStoryChapter']}
        expected_extra = {sid for act in self.tables['ExtraStoryAct']
                          if areas.get(act['areaId']) in chapter_ids for sid in act['stageIdList']}
        output_extra = {stage['id'] for chapter in self.proto['extra'] for stage in chapter['stages']}
        self.assertEqual(output_extra, expected_extra)

    def test_present_recommendations_match_2_9_constraints(self):
        items = {r['id']: r for r in self.proto['catalog'] if r['gear']}
        avatars = {r['avatarID']: r for r in self.tables['AvatarData']}
        limit = next(r['cost'] for r in self.tables['AvatarLevelData'] if r['level'] == 80)
        count = 0
        for avatar in self.proto['valkyries']:
            for tier, ids in avatar['advIds'].items():
                count += 1
                slots = ('weapon', 'st1', 'st2', 'st3')
                rows = [items[ids[slot]] for slot in slots]
                self.assertEqual([r['name'] for r in rows], [avatar['adv'][tier][slot] for slot in slots])
                self.assertIn(rows[0]['baseType'], avatars[avatar['id']]['weaponBaseTypeList'])
                self.assertEqual([r['baseType'] for r in rows[1:]], [1, 2, 3])
                self.assertLessEqual(sum(self.proto['gearForms'][str(r['id'])][-1]['cost'] for r in rows), limit)
        self.assertGreater(count, 0)

    def test_invalid_native_recommendation_uses_labeled_local_fallback(self):
        from generate_ui29 import TABLES, generate
        tables = read_tables(os.environ['BH29_EXCEL_CAB'], TABLES)
        native = next(r for r in tables['NewbieEquipAdv'] if r['equipAdvID'] == 1011)
        native['weaponAdvID'] = 0
        expected = {r['avatarID'] for r in tables['AvatarData']}
        result, _, issues = generate(tables, expected)
        avatar = next(r for r in result['valkyries'] if r['id'] == 101)
        self.assertEqual(avatar['recommendationEvidence']['newbie']['source'], 'local_starter')
        self.assertEqual(avatar['recommendationEvidence']['newbie']['sourceIds'][0],
                         next(r for r in tables['AvatarData'] if r['avatarID'] == 101)['initialWeapon'])
        self.assertTrue(any(r['avatar'] == 101 and r['tier'] == 'newbie'
                            and r['source'] == 'CN29_NewbieEquipAdv' for r in issues['rejectedRecommendations']))

    def test_all_recommendations_exist_and_are_legal(self):
        items = {r['id']: r for r in self.proto['catalog'] if r['gear']}
        avatars = {r['avatarID']: r for r in self.tables['AvatarData']}
        cost_limit = next(r['cost'] for r in self.tables['AvatarLevelData'] if r['level'] == 80)
        levels = {r['level']: r['cost'] for r in self.tables['AvatarLevelData']}
        native = {r['equipAdvID']: r for r in self.tables['NewbieEquipAdv']}
        self.assertEqual(set(native), {r['avatarID'] * 10 + n for r in self.tables['AvatarData'] for n in (1, 2)})
        slots = ('weapon', 'st1', 'st2', 'st3')
        for avatar in self.proto['valkyries']:
            for tier in ('newbie', 'superior'):
                with self.subTest(avatar=avatar['id'], tier=tier):
                    self.assertIn(tier, avatar['advIds'])
                    ids = avatar['advIds'][tier]
                    rows = [items[ids[slot]] for slot in slots]
                    self.assertEqual([r['name'] for r in rows], [avatar['adv'][tier][slot] for slot in slots])
                    self.assertIn(rows[0]['baseType'], avatars[avatar['id']]['weaponBaseTypeList'])
                    self.assertEqual([r['baseType'] for r in rows[1:]], [1, 2, 3])
                    chains = [self.proto['gearForms'][str(row['id'])] for row in rows]
                    for slot, chain in enumerate(chains):
                        for form in chain:
                            if slot == 0:
                                self.assertIn(form['baseType'], avatars[avatar['id']]['weaponBaseTypeList'])
                            else:
                                self.assertEqual(form['slot'], slot)
                    first_cost = sum(chain[0]['cost'] for chain in chains)
                    max_cost = sum(chain[-1]['cost'] for chain in chains)
                    evidence = avatar['recommendationEvidence'][tier]
                    native_id = avatar['id'] * 10 + (1 if tier == 'newbie' else 2)
                    self.assertEqual(evidence['equipAdvID'], native_id)
                    if evidence['source'] == 'CN29_NewbieEquipAdv':
                        row = native[native_id]
                        expected_ids = [row[k] for k in ('weaponAdvID', 'stigmataAdv1ID', 'stigmataAdv2ID', 'stigmataAdv3ID')]
                        self.assertEqual(evidence['sourceIds'], expected_ids)
                        self.assertEqual([ids[slot] for slot in slots],
                                         [self.proto['gearRoots'][str(i)] for i in expected_ids])
                    self.assertEqual((evidence['initialCost'], evidence['maxCost']), (first_cost, max_cost))
                    for value, key in ((first_cost, 'initialMinAvatarLevel'), (max_cost, 'maxMinAvatarLevel')):
                        minimum = evidence[key]
                        self.assertGreaterEqual(levels[minimum], value)
                        self.assertTrue(all(cost < value for level, cost in levels.items() if level < minimum))
                    self.assertLessEqual(max_cost, cost_limit)

    def test_extra_story_lines_preserve_source_relations(self):
        source = {r['storyLineId']: r for r in self.tables['ExtraStoryLine']}
        chapters = {r['id']: r for r in self.proto['extra']}
        lines = self.story['extraStoryLines']
        self.assertEqual({r['id'] for r in lines}, set(source))
        for line in lines:
            row = source[line['id']]
            self.assertEqual((line['storyChapterId'], line['challengeChapterId'], line['cgIds']),
                             (row['storyChapterId'], row['challengeChapterId'], row['CGGroup']))
            for key, role in (('storyChapterId', 'story'), ('challengeChapterId', 'challenge')):
                self.assertEqual((chapters[line[key]]['lineId'], chapters[line[key]]['lineRole']), (line['id'], role))

    def test_all_extra_chapters_have_stages(self):
        chapters = {r['chapterId'] for r in self.tables['ExtraStoryChapter']} - set(range(1, 12))
        self.assertEqual(chapters, set(range(101, 113)))
        self.assertEqual({r['id'] for r in self.proto['extra']}, chapters)
        self.assertEqual(len(self.story['extraStoryLines']), 6)
        self.assertEqual(sum(len(r['stages']) for r in self.proto['extra']), 107)
        self.assertTrue(all(r['stages'] and r['coverPath'] not in ('', '0') for r in self.proto['extra']))

    def test_legacy_chapters_lack_direct_act_relations(self):
        legacy = set(range(1, 12))
        area_chapter = {r['areaId']: r['chapterId'] for r in self.tables['ExtraStoryArea']}
        self.assertFalse([r for r in self.tables['ExtraStoryAct']
                          if area_chapter.get(r['areaId']) in legacy])
        stage = next(r for r in self.tables['StageData_Main'] if r['levelId'] == 210101)
        self.assertEqual(stage['type'], 7)
        self.assertEqual((stage['chapterId'], stage['actId']), (0, 0))

    def test_fallback_manifest_matches_output_and_sources(self):
        import hashlib
        manifest = json.loads((self.out / 'fallback-manifest.json').read_text(encoding='utf8'))
        catalog = {row['id']: row for row in self.proto['catalog'] if row['cat'] == '材料'}
        retired = manifest['retired']
        self.assertEqual([r['id'] for r in retired], [9011])
        source = next(r for r in self.tables['MaterialData'] if r['ID'] == 9011)
        self.assertEqual(retired[0]['title_key'], source['displayTitle'])
        self.assertEqual(retired[0]['title'], self.tables['TextMap'][source['displayTitle']])
        self.assertEqual(retired[0]['title'], '导师功勋 - 废弃')
        self.assertEqual(retired[0]['cab_sha256'], hashlib.sha256(Path(os.environ['BH29_EXCEL_CAB']).read_bytes()).hexdigest())
        self.assertEqual({r['id'] for r in manifest['missing']},
                         {r['id'] for r in catalog.values() if not r.get('icon')} - {9011})
        self.assertEqual(len({r['id'] for r in manifest['added']}), len(manifest['added']))
        report = json.loads((self.out / 'artwork-report.json').read_text(encoding='utf8'))
        banner_manifest = self.out / 'gm-banners.json'
        banners = json.loads(banner_manifest.read_text(encoding='utf8')) if banner_manifest.is_file() else []
        with ZipFile(self.out / 'artwork.zip') as output:
            maps = {
                'PicMapOW01.png': 'a613c159c6ca7619b864e9e0f369df2a298a946007408a721cd07a2ebbd3baa0',
                'PicMapOW02.png': 'a1d6a185a0eaaaa9cde1d80634cfc8ddd1f4f59a5752d453288f5e5b66da9e39',
            }
            for name, digest in maps.items():
                self.assertEqual(hashlib.sha256(output.read('prototype-assets/spriteoutput/openworld/' + name)).hexdigest(), digest)
            self.assertEqual(len(set(output.namelist())), len(output.namelist()))
            self.assertEqual(report['images'] + len(banners) + len(maps), len(output.namelist()))
            self.assertEqual(report['base_images'] + len(manifest['added']), report['images'])
            self.assertEqual(report['retired'], manifest['retired'])
            for row in banners:
                self.assertEqual(hashlib.sha256(output.read(row['member'])).hexdigest(), row['sha256'])
            for row in manifest['added']:
                with self.subTest(id=row['id']):
                    self.assertEqual(hashlib.sha256(output.read(catalog[row['id']]['icon'])).hexdigest(), row['png_sha256'])
                    if row.get('source_path'):
                        if row.get('source_offset') is not None:
                            with Path(row['source_path']).open('rb') as sf:
                                sf.seek(row['source_offset'])
                                raw = sf.read(row['source_length'])
                        else:
                            raw = Path(row['source_path']).read_bytes()
                    else:
                        with ZipFile(row['source_archive']) as outer:
                            if row.get('nested_obb'):
                                with outer.open(row['nested_obb']) as nested, ZipFile(nested) as inner:
                                    raw = inner.read(row['source_member'])
                            else:
                                raw = outer.read(row['source_member'])
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), row['source_sha256'])
            for row in manifest['shared']:
                self.assertTrue(all(catalog[i]['icon'] == catalog[row['id']]['icon'] for i in row['source_ids']))

    def test_artwork_for_all_requested_items_decodes(self):
        from io import BytesIO
        from PIL import Image
        retired = json.loads((self.out / 'fallback-manifest.json').read_text(encoding='utf8'))['retired']
        self.assertEqual([r['id'] for r in retired], [9011])
        source = next(r for r in self.tables['MaterialData'] if r['ID'] == 9011)
        self.assertEqual(self.tables['TextMap'][source['displayTitle']], '导师功勋 - 废弃')
        registry = json.loads(Path(__file__).with_name('confirmed_missing29.json').read_text(encoding='utf8'))
        self.assertEqual(registry['status'], 'CONFIRMED_MISSING')
        known = registry['material_to_icon_id']
        self.assertEqual((len(known), len(set(known.values()))), (41, 26))
        materials = {str(r['id']): r for r in self.proto['catalog'] if r['cat'] == '材料'}
        for identity, icon_id in known.items():
            row = materials[identity]
            self.assertFalse(row.get('icon'), f'Review recovered material {identity}')
            self.assertRegex(row['iconPath'], rf'(?<![0-9]){icon_id}(_truecolor)?$')
        targets = [(r, 'icon') for r in self.proto['catalog']
                   if r['cat'] != '材料' or (r['id'] != 9011 and str(r['id']) not in known)]
        targets += [(r, 'icon') for r in self.proto['avatars'].values()]
        targets += [(r, 'cover') for r in self.proto['extra']]
        with ZipFile(self.out / 'artwork.zip') as archive:
            for row, key in targets:
                with self.subTest(id=row.get('id'), key=key):
                    self.assertTrue(row.get(key), row)
                    data = archive.read(row[key])
                    self.assertTrue(data)
                    with Image.open(BytesIO(data)) as image:
                        image.load()
            for chapter in self.story['chapters']:
                path = self.proto['chapterCovers'][str(chapter['id'])]
                with Image.open(BytesIO(archive.read(path))) as image:
                    image.load()


if __name__ == '__main__':
    unittest.main()
