"""Run with BH3_CG_BASE_APK pointing to the unpatched R101 candidate."""
import os
import unittest
from zipfile import ZipFile

if __package__:
    from . import story_cg29 as cg
else:
    import story_cg29 as cg


@unittest.skipUnless(os.environ.get('BH3_CG_BASE_APK'), 'requires B29 source assets')
class StoryMovieTests(unittest.TestCase):
    def test_story_trial_slots_match_original_tables(self):
        from pathlib import Path
        import runpy
        import UnityPy
        server = Path(__file__).resolve().parents[2] / 'server29'
        battle = runpy.run_path(str(server / 'modules29/battle_stage.py'))
        stages = battle['main_catalog']()['stages']
        with ZipFile(os.environ['BH3_CG_BASE_APK']) as apk:
            sf, = UnityPy.load(apk.read(cg.EXCEL)).files.values()
        tables = {o.peek_name(): o.read_typetree()['itemList'] for o in sf.objects.values()
                  if o.type.name == 'MonoBehaviour' and o.peek_name() in ('LevelTrialData', 'AvatarTrialData')}
        suits = {r['ID']: r['avatarID'] for r in tables['AvatarTrialData']}
        actual = {}
        for r in tables['LevelTrialData']:
            stage = stages.get(str(r['stageID']))
            if stage is None:
                continue
            self.assertEqual((r['isAutoSelect'], r['isSaveTeam']), (1, 0))
            self.assertEqual(stage['trial']['avatarList'], r['avatarList'])
            self.assertEqual(stage['trial']['allowedPlayerAvatar'], r['allowedPlayerAvatar'])
            actual.update({i: suits[i] for i in r['avatarList']})
        self.assertEqual(actual, battle['STORY_TRIAL_AVATARS'])

    def test_onboarding_targets_and_table_boundary(self):
        import UnityPy
        with ZipFile(os.environ['BH3_CG_BASE_APK']) as apk:
            raw = apk.read(cg.EXCEL)
        result = cg.onboarding_assets(raw)
        before, = UnityPy.load(raw).files.values()
        after, = UnityPy.load(result).files.values()
        self.assertEqual(before.objects.keys(), after.objects.keys())
        changed = {o.peek_name(): pid for pid, o in before.objects.items()
                   if o.get_raw_data() != after.objects[pid].get_raw_data()}
        self.assertEqual(set(changed), {'TutorialData', 'TutorialStepData', 'TextMap'})

        def compare(table, key, allowed, additions=()):
            def rows(sf):
                values = sf.objects[changed[table]].read_typetree()['itemList']
                result = {r[key]: r for r in values}
                self.assertEqual(len(values), len(result))
                return result
            src, dst = rows(before), rows(after)
            self.assertEqual([*src, *additions], list(dst))
            self.assertEqual({k for k in src if src[k] != dst[k]}, allowed)
            return dst

        guides = compare('TutorialData', 'id', {1060, 1061, 1062, 1072, 1074})
        self.assertEqual([guides[g]['triggerMinLevel'] for g in (1060, 1061, 1062, 1072, 1074)],
                         [7, 7, 9, 9, 9])
        for guide in (1061, 1074):
            self.assertEqual([guides[guide][f] for f in ('triggerOnDoing', 'triggerOnFinish', 'triggerOnClose')],
                             [1, 1, 1])
        steps = compare('TutorialStepData', 'id', {10614, 10714, 10741})
        reward = steps[guides[1061]['startStepID']]
        self.assertEqual((reward['stepType'], reward['FinishOnStart'], reward['nextStepID']),
                         (3, [1061], 10614))
        self.assertEqual(steps[10713]['nextStepID'], 10714)
        for step in (10614, 10714, 10741):
            self.assertEqual((steps[step]['targetUIPath'], steps[step]['nextStepID']), ('', 0))
        self.assertEqual(steps[10741]['FinishOnEnd'], [1074])
        trials = ('雷电女王的鬼铠', '次元边界突破', '血色玫瑰', '神恩颂歌')
        added = [f'Material{field}_{i}' for i in range(110081, 110085) for field in ('Title', 'Detail')]
        text = compare('TextMap', 'ID', {'Tutorial_10614', 'Tutorial_10714', 'Tutorial_10741'}, added)
        for i, name in enumerate(trials, 110081):
            self.assertEqual(text[f'MaterialTitle_{i}']['Text'], f'{name}试用卡（3天）')
            self.assertIn(f'试用「{name}」3天', text[f'MaterialDetail_{i}']['Text'])
        self.assertIn('标配补给卡', text['Tutorial_10614']['Text'])
        self.assertIn('试用关', text['Tutorial_10741']['Text'])
        self.assertIn('汉娜（上）', text['Tutorial_10714']['Text'])
        with self.assertRaises(ValueError):
            cg.onboarding_assets(result)

    def patch(self, key, change):
        import UnityPy
        with ZipFile(os.environ['BH3_CG_BASE_APK']) as apk:
            raw = apk.read('assets/bin/Data/r2a3-v2-' + key + '.assets')
        source, = UnityPy.load(raw).files.values()
        before, = UnityPy.load(raw).files.values()
        target = change(source)
        after, = UnityPy.load(source.save()).files.values()
        self.assertEqual(before.objects.keys(), after.objects.keys())
        self.assertEqual([k for k, obj in after.objects.items()
                          if obj.get_raw_data() != before.objects[k].get_raw_data()], [target])
        with self.assertRaises(ValueError):
            change(after)
        return before.objects[target].read_typetree(), after.objects[target].read_typetree()

    def test_native_login(self):
        before, after = self.patch('excel', cg.patch_login)
        next(r for r in before['itemList'] if r['name'] == 'PlayNewVersionPV')['value'] = 'true'
        self.assertEqual(before, after)

    def test_legacy_act_rewards(self):
        before, after = self.patch('excel', cg.patch_act_thresholds)
        for row in before['itemList']:
            if row['difficulty'] == 1 and row['actId'] in (205, 206):
                limits = (3, 4, 6) if row['actId'] == 205 else (6, 9, 12)
                for i, value in enumerate(limits, 1):
                    row[f'challengeNum{i}'] = value
        self.assertEqual(before, after)

    def test_tutorial_status(self):
        from lupa.lua51 import LuaRuntime
        _, after = self.patch('setting', cg.patch_opening)
        for status in range(5):
            lua = LuaRuntime(encoding=None)
            lua.execute(b'require=function() return {} end; LevelDesign={'
                        b'CreateCoroutine=function(self,f) return f end,'
                        b'GetLevelStatus=function() return %d end}' % status)
            level = lua.execute(after['m_Script'].encode('utf8', 'surrogateescape'))
            video = level[b'leveldata'][b'section_1'][b'startVideo']
            if status < 3:
                self.assertEqual((video[b'videoId'], video[b'mode']), (40001, b'Normal'))
            else:
                self.assertIsNone(video)
