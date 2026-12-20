"""Long-running B29 main path audit. Run directly with --claim or without it."""
import argparse
import time
from unittest.mock import patch

from test_story_missions import StoryMissionsTests, battle_stage, game29, story_missions
from modules29 import core_login, resource_recovery


def route(stages, chapter):
    sid = chapter['chapterMaxLevelID']
    path = []
    while sid and stages[str(sid)]['chapterId'] == chapter['chapterId']:
        if sid in path:
            raise ValueError(f'Cycle at {sid}')
        path.append(sid)
        parents = stages[str(sid)]['preLevelID']
        if len(parents) > 1:
            raise ValueError(f'Branch requires explicit routing at {sid}')
        sid = next(iter(parents), 0)
    return reversed(path)


def collect(case):
    for _ in range(len(story_missions.ROWS) + 1):
        rows = case.snapshot()[0]
        ready = [mid for mid, v in rows.items() if v[0] == 3 and mid in story_missions.ROWS]
        if not ready:
            return
        for mid in ready:
            case.assertEqual(case.claim(mid)[2], 0, mid)
    case.fail('Story rewards did not converge')


def run(case, claim, all_stages=False):
    catalog = battle_stage.main_catalog()
    stages = catalog['stages']
    now = start = int(time.time())
    spent = refunded = 0

    def clear(sid):
        nonlocal now, spent, refunded
        main = case.save.reload()['main']
        missing = stages[str(sid)]['staminaCost'] - main['stamina']
        if missing > 0:
            now += missing * main['stamina_recover_config_time']
        body, reply = case.complete_stage(sid)
        receipt = case.save.data['stage_runtime']['settlements'][-1]
        spent += receipt['stamina_spent']
        refunded += receipt['stamina_refund']
        case.assertEqual(battle_stage.end(case.save, body, case.c, case.catalog), (46, reply, 0))
        return body, reply

    previous = None
    count = repeats = 0
    with patch.object(resource_recovery, 'clock', lambda: now):
        for chapter in catalog['chapters']:
            for sid in route(stages, chapter):
                level = stages[str(sid)]['unlockPlayerLevel']
                n = 0
                while case.save.reload()['main']['level'] < level:
                    case.assertLess(n, 500, sid)
                    clear(previous)
                    n += 1
                if n:
                    print(f'{sid} needs Lv.{level}, repeated {previous} x{n}', flush=True)
                    repeats += n
                state = case.save.reload()
                visible = battle_stage.project_main_stages(state) + state['stages']
                case.assertIn(sid, {s['id'] for s in visible})
                clear(sid)
                if claim:
                    collect(case)
                previous = sid
                count += 1
            case.save = game29.Save(case.path)
            core_login.main_data(case.save, b'', case.c)
            state = case.save.reload()
            case.assertIn(chapter['chapterId'], state['finished_chapter_list'])
            print('chapter', chapter['chapterId'], 'level', state['main']['level'],
                  'claims', len(state.get('mission_claims', [])), 'stamina', state['main']['stamina'],
                  'coins', state['main']['scoin'], 'lead', state['avatars'][0]['level'], flush=True)
        print('clears', count, 'replays', repeats, 'recovery_sec', now-start, 'spent', spent)
        case.assertEqual((count, repeats, now-start), (155, 0, 0))
        if all_stages:
            # No GM progress and no XP farming. Work through the available branches.
            done = battle_stage.MainProgress(state).cleared
            remaining = set(map(int, stages)) - done
            for difficulty in (1, 2, 3):
                pending = {i for i in remaining if stages[str(i)]['difficulty'] == difficulty}
                while pending:
                    access = battle_stage.MainProgress(case.save.reload())
                    available = sorted(i for i in pending if access.allows(stages[str(i)]))
                    case.assertTrue(available, (access.level, sorted(pending)[:8]))
                    for sid in available:
                        clear(sid)
                        if claim:
                            collect(case)
                        pending.remove(sid)
                        count += 1
                case.save = game29.Save(case.path)
                state = case.save.reload()
                print('mode', difficulty, 'clears', count, 'level', state['main']['level'],
                      'stamina', state['main']['stamina'], 'spent', spent, 'refunded', refunded,
                      'recovery_sec', now-start, 'coins', state['main']['scoin'], flush=True)
            case.assertEqual(len(battle_stage.MainProgress(state).cleared), len(stages))
            case.assertGreaterEqual(state['main']['level'], 76)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--claim', action='store_true')
    parser.add_argument('--all-stages', action='store_true')
    args = parser.parse_args()
    test = StoryMissionsTests()
    try:
        test.setUp()
        run(test, args.claim, args.all_stages)
    finally:
        test.doCleanups()
