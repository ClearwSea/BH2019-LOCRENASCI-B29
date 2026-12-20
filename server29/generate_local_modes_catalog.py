"""Project 2.9 mode rows and the explicitly local SEA 2.4 rotation policy."""
import hashlib, json, os, sys
import dev_paths29
from pathlib import Path
root = Path(os.environ.get('BH3_B29_B24_ROOT') or
            dev_paths29.LEGACY.parent / 'bh3-2018/legacy/2018-before-split/original')
base = dev_paths29.LEGACY / 'stigmata-fix-20261107'
sys.path[:0] = [str(root / 'tools'), str(dev_paths29.LEGACY / 'release-v0.2.1/source/src'),
                str(base / 'deps'), str(dev_paths29.LEGACY / 'release-v0.1.2/staging/BH2017-LOCRENASCI-Builder/tools/python/Lib/site-packages')]
os.environ['BH3_CLIENT19_ANALYSIS_DIR'] = str(base / 'work/generated-data/extracted/client19')
from modules24.presets_gm import read_native_catalog, _available
from modules24.weekday_training import ACTIVITY_IDS
from modules24.modes_social import _EXBOSS_ROTATION
apk = base / 'inputs/client24.apk'
old_tables = read_native_catalog(apk, ('weekdayactivityschedule', 'extrastorychapter'))
old = old_tables['weekdayactivityschedule']
days = {}
for identity in ACTIVITY_IDS:
    rows = [r for r in old if int(r['ActivityId']) == identity and
            ('overseas' in r['EffectRegionList'].split(',') or 'all' in r['EffectRegionList'].split(','))]
    days[identity] = sorted({int(x) for r in rows for x in r['WeekDayList'].split(',') if x})
    if not days[identity]: raise ValueError('missing SEA weekday schedule')
sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy
source = dev_paths29.REFERENCE / 'v29-excel.cab'
names = {'WeekDayActivity', 'ExBossConfig', 'ExBossMonsterData', 'WorldMap', 'ExtraStoryChapter', 'ExtraStoryArea', 'ExtraStoryAct', 'ExtraStoryLine', 'StageData_Main', 'ExtraStoryChallengeMode', 'ExtraStoryThemeSchedule', 'ExtraStoryThemeData', 'EndlessGroup', 'EndlessPlayerGroup'}
tables = {}
for obj in UnityPy.load(str(source)).objects:
    if obj.type.name == 'MonoBehaviour' and obj.peek_name() in names:
        table = obj.read_typetree()
        tables[table['m_Name']] = table['itemList']
if set(tables) != names: raise ValueError('missing 2.9 table')
activities = []
for row in tables['WeekDayActivity']:
    identity = row['weekDayActivityID']
    if identity in days:
        activities.append({'id': identity, 'days': days[identity], 'stages': row['levelIDList'],
                           'min_level': row['minPlayerLevel']})
if {x['id'] for x in activities} != set(ACTIVITY_IDS): raise ValueError('missing 2.9 activity')
ids = {r['BossId'] for r in tables['ExBossMonsterData']}
if any(x not in ids for group in _EXBOSS_ROTATION for x in group): raise ValueError('2.4 boss absent in 2.9')
world = next(r for r in tables['WorldMap'] if r['ID'] == 8)
old_keys = {int(r['chapterId']): int(r['isNeedKey']) for r in old_tables['extrastorychapter'] if _available(r)}
story_chapters = {r['storyChapterId'] for r in tables['ExtraStoryLine']}
story_areas = {r['areaId'] for r in tables['ExtraStoryArea'] if r['chapterId'] in story_chapters}
story_acts = [r for r in tables['ExtraStoryAct'] if r['areaId'] in story_areas]
story_stages = {sid for row in story_acts for sid in row['stageIdList']}
# Keep referenced predecessor rows too; their maxProgress is used only to
# interpret actual saved progress, never to invent completion.
stage_index = {r['levelId']: r for r in tables['StageData_Main']}
predecessors = {sid for stage in story_stages for sid in stage_index[stage]['preLevelID'] if sid}
predecessors |= {r['unlockStageId'] for r in tables['ExtraStoryLine'] if r['unlockStageId']}
selected = story_stages | predecessors
if any(sid not in stage_index for sid in selected): raise ValueError('missing story stage or predecessor')
projection = {'source_cn29': {'path': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()},
              'source_sea24': {'path': str(apk), 'sha256': hashlib.sha256(apk.read_bytes()).hexdigest(),
                               'policy': 'weekday_training.py and modes_social.py offline rotation; not a 2.9 official schedule'},
              'activities': activities, 'boss_rotation': _EXBOSS_ROTATION,
              'boss_configs': [{k:r[k] for k in ('ID','levelLimitMin','levelLimitMax')} for r in tables['ExBossConfig']],
              'boss_cover': world['EntryImagePath'],
              'story_lines': [{k:r[k] for k in ('storyLineId','storyChapterId','unlockStoryLine','unlockStageId')} for r in tables['ExtraStoryLine']],
              'story_act_stages': [{'areaId': r['areaId'], 'stageIdList': r['stageIdList']} for r in story_acts],
              'story_stage_rows': [{k:stage_index[sid][k] for k in ('levelId','type','preLevelID','unlockPlayerLevel','unlockStarNum','maxProgress')} for sid in sorted(selected)],
              'endless_groups': [{k:r[k] for k in ('groupLevel','playerGroup','groupHardLevel','baseHardLevel')} for r in tables['EndlessGroup']],
              'endless_player_groups': [{k:r[k] for k in ('playerGroup','minPlayerLevel','maxPlayerLevel')} for r in tables['EndlessPlayerGroup']],
              'chapters': [{k:r[k] for k in ('chapterId','minPlayerLevel','beginTime','endTime')} for r in tables['ExtraStoryChapter']],
              'sea24_chapter_key_policy': old_keys,
              'challenge_modes': [{k:r[k] for k in ('chapterId','difficulty','unlockTeamLv','firstAreaID','areaList')} for r in tables['ExtraStoryChallengeMode']],
              'theme_schedules': [{k:r[k] for k in ('ID','beginTime','endTime','chapterList','themeID')} for r in tables['ExtraStoryThemeSchedule']],
              'theme_ids': [r['themeID'] for r in tables['ExtraStoryThemeData']],
              'areas': [{k:r[k] for k in ('areaId','chapterId','beginTime','endTime')} for r in tables['ExtraStoryArea']],
              'acts': [{k:r[k] for k in ('actId','areaId','actType')} for r in tables['ExtraStoryAct']]}
Path(__file__).with_name('fixtures').joinpath('local_modes_catalog.json').write_text(json.dumps(projection,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
