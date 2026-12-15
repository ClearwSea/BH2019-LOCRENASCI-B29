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
