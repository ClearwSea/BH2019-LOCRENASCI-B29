"""Project the save editor's validation tables from the CN 2.9 CAB."""

import argparse
import json
from pathlib import Path
import sys

from table29 import read_tables


FIELDS = {
    'stages': ('StageData_Main', ('levelId', 'chapterId', 'difficulty', 'type', 'maxProgress',
                                  'preLevelID', 'challengeList', 'unlockPlayerLevel', 'unlockStarNum')),
    'extra_acts': ('ExtraStoryAct', ('actId', 'areaId', 'stageIdList', 'CgID')),
    'extra_areas': ('ExtraStoryArea', ('areaId', 'chapterId')),
    'extra_chapters': ('ExtraStoryChapter', ('chapterId', 'minPlayerLevel')),
    'chapters': ('ChapterData', ('chapterId', 'chapterMaxLevelID')),
    'cabins': ('CabinLevelData', ('cabinType', 'level', 'playerLevelNeed')),
    'tutorials': ('TutorialData', ('id', 'triggerMissionID', 'triggerMinLevel', 'triggerMaxLevel')),
    'cg': ('CgData', ('CgID', 'levelID', 'levelIDBegin', 'levelIDEnd', 'initialUnlock')),
    'weapon_costs': ('WeaponData', ('ID', 'baseType', 'maxLv', 'cost', 'rarity')),
    'stigmata_costs': ('StigmataData', ('ID', 'baseType', 'maxLv', 'cost', 'rarity')),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cab', type=Path, required=True)
    parser.add_argument('--unitypy-path', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.unitypy_path))
    tables = read_tables(args.cab, {name for name, _ in FIELDS.values()})
    result = {'source': 'CN 2.9 local v29-excel.cab; JP equivalence not proven'}
    for destination, (table, columns) in FIELDS.items():
        rows = tables[table]
        if destination == 'extra_chapters':
            rows = [row for row in rows if row['chapterId'] not in range(1, 12)]
        result[destination] = [{column: row[column] for column in columns} for row in rows]
    args.output.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n', encoding='utf8')


if __name__ == '__main__':
    main()
