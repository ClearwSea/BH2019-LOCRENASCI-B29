"""Project IDs from the locally verified CN 2.9 CAB for read-only entry responses."""
import hashlib
import json
import sys
import dev_paths29
from pathlib import Path

reference = dev_paths29.REFERENCE
sys.path.insert(0, str(reference / 'packages'))
import UnityPy
source = reference / 'v29-excel.cab'
names = {'WeekDayActivity': ('weekDayActivityID',),
         'ExtraStoryChapter': ('chapterId', 'minPlayerLevel'),
         'ExtraStoryArea': ('areaId', 'chapterId'),
         'ExtraStoryAct': ('actId', 'areaId'),
         'WorldMap': ('ID', 'FeatureType', 'UnlockLevel', 'EntryTitle'),
         'WorldMapSchedule': ('ID', 'WorldMapID', 'BeginTime', 'EndTime',
                              'AdvanceTime', 'HighLightMinLv', 'HighLightMaxLv', 'Weight')}
tables = {}
for obj in UnityPy.load(str(source)).objects:
    if obj.type.name == 'MonoBehaviour' and obj.peek_name() in names:
        t = obj.read_typetree()
        tables[t['m_Name']] = {'path_id': obj.path_id, 'rows': [
            {key: row[key] for key in names[t['m_Name']]} for row in t['itemList']]}
if set(tables) != set(names):
    raise ValueError('missing entry tables')
maps = [row for row in tables['WorldMap']['rows'] if row['FeatureType'] in (1, 2, 3, 5, 7, 9) or row['ID'] in (5, 2042)]
tables['WorldMap']['rows'] = maps
map_ids = {row['ID'] for row in maps}
schedules = []
for row in tables['WorldMapSchedule']['rows']:
    if row['WorldMapID'] in map_ids:
        if row['WorldMapID'] == 2042:
            row = dict(row, EndTime='2099-04-14 03:59:59')
        schedules.append(row)
tables['WorldMapSchedule']['rows'] = schedules
out = {'source': str(source), 'sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
       'scope': 'CN 2.9 table IDs; JP table equivalence and runtime behavior OPEN', 'tables': tables}
Path(__file__).with_name('fixtures').joinpath('entry_catalog.json').write_text(
    json.dumps(out, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf8')
