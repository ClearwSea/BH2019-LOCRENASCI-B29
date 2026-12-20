"""R117 main-story graph, difficulty state and battle admission."""
import hashlib
import unittest

import game29
import test_story_missions as story
from modules29 import battle_stage as battle, core_login


def cleared(sid, stars=3):
    return dict(id=sid, progress=1, challenge_index_list=list(range(stars)))


class StoryGraph(unittest.TestCase):
    def test_all_routes_and_act_rewards_reachable(self):
        cat = battle.main_catalog()
        state = dict(main=dict(level=80), stages=[])
        unseen = {int(sid) for sid in cat['stages']}
        self.assertEqual(len(unseen), 628)
        while unseen:
            available = {r['id'] for r in battle.project_main_stages(state)}
            self.assertTrue(available, sorted(unseen))
            self.assertLessEqual(available, unseen)
            for sid in available:
                self.assertTrue(unseen.isdisjoint(cat['stages'][str(sid)]['preLevelID']))
            state['stages'].extend(cleared(sid) for sid in available)
            unseen -= available
        self.assertEqual(battle.completed_chapters(state), list(range(1,12)))
        progress = battle.MainProgress(state)
        for entry in cat['act_challenges'].values():
            stars = progress.act_stars(entry['actId'], entry['difficulty'])
            thresholds = [t['num'] for t in entry['tiers']]
            self.assertEqual(thresholds, sorted(set(thresholds)))
            self.assertLessEqual(max(thresholds), stars, entry)

    def test_all_star_gates_at_boundary(self):
        stages = list(battle.main_catalog()['stages'].values())
        tested = 0
        for row in stages:
            required = row['unlockStarNum']
            if not required:
                continue
            tested += 1
            group = row['chapterId'], row['difficulty']
            ids = sorted(r['levelId'] for r in stages if (r['chapterId'], r['difficulty']) == group
                         and r['levelId'] < row['levelId'])
            self.assertTrue(set(row['preLevelID']) <= set(ids))
            saved = [cleared(i, min(3, max(0, required-1-3*n))) for n,i in enumerate(ids)]
            saved += [cleared(10501), cleared(20501), cleared(30501)]
            state = dict(main=dict(level=80), stages=saved)
            self.assertFalse(battle.MainProgress(state).allows(row))
            saved[(required-1)//3]['challenge_index_list'].append((required-1)%3)
            self.assertTrue(battle.MainProgress(state).allows(row))
        self.assertEqual(tested, 60)


class StoryAccess(unittest.TestCase):
    setUp = story.StoryMissionsTests.setUp
    complete_stage = story.StoryMissionsTests.complete_stage
    snapshot = story.StoryMissionsTests.snapshot

    def seed(self, *ids, level=80):
        state = self.save.reload()
        state['main']['level'] = level
        state['stages'] = [cleared(i) for i in ids]
        self.save.commit()

    def visible(self, sid=0):
        _, wire, rc = core_login.stage_data(self.save, self.c.field(1,sid), self.c)
        self.assertEqual(rc, 0)
        rows = [self.c.decode(x)[1][0] for x in self.c.decode(wire).get(2, ())]
        self.assertEqual(len(rows), len(set(rows)))
        return set(rows)

    def start(self, sid, expected=0):
        req = story.story_entry(self.c, sid)
        response, wire, rc = battle.begin(self.save, req, self.c, self.catalog)
        self.assertEqual((response,rc), (44,expected), sid)
        return wire

    def test_2_3_device_trial_request_restart_and_wrong_teams(self):
        self.seed(10202, level=9)
        f = self.c.field
        def begin(*ids, samples=()):
            body = (f(1, 10203) + b''.join(f(2, i) for i in ids) + f(3, 21002) +
                    f(4, 0) + b''.join(f(5, i) for i in samples))
            return battle.begin(self.save, body, self.c, self.catalog)

        # Both devices sent 501 in the usual party slots, without field 5.
        first = begin(501, 0, 0)
        self.assertEqual(first[2], 0)
        self.save = game29.Save(self.path)
        original = self.path.read_bytes()
        self.assertEqual(begin(501, 0, 0), first)
        active = self.save.data['stage_runtime']['active']
        self.assertEqual((active['avatar_ids'], active['trial_ids']), ([], [1281]))
        for ids, samples in [([101], []), ([501, 101], []), ([501, 501], []),
                             ([501], [1281]), ([], [1273]), ([1281], [])]:
            self.assertEqual(begin(*ids, samples=samples)[2], 5)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(battle.begin(self.save, story.story_entry(self.c, 10203), self.c, self.catalog), first)
        self.complete_stage(10203)
        state = self.save.reload()
        self.assertFalse(any(r['id'] == 501 and r.get('star') for r in state['avatars']))
        self.assertEqual(begin(samples=[1281])[2], 0)

    def test_mixed_trial_uses_owned_slots_only_for_personal_xp(self):
        row = battle.main_catalog()['stages']['10601']
        self.seed(*row['preLevelID'], 10105)
        core_login.main_data(self.save, b'', self.c)

        def begin(ids):
            req = self.c.field(1, 10601) + b''.join(self.c.field(2, i) for i in ids)
            return battle.begin(self.save, req, self.c, self.catalog)[2]

        def trained():
            return {a['id']: (a['level'], a['exp']) for a in self.save.reload()['avatars'] if a.get('star')}

        before = trained()
        self.assertEqual(begin([201]), 5)
        self.assertEqual(begin([101, 501]), 5)
        self.assertEqual(begin([101, 201, 201]), 5)
        self.assertEqual(begin([101, 201, 0]), 0)
        active = self.save.data['stage_runtime']['active']
        self.assertEqual((active['avatar_ids'], active['trial_ids']), ([201], row['trial']['avatarList']))
        f = self.c.field
        report = f(1, 10601) + f(2, 1)
        signature = hashlib.sha256(report + active['sign_key'].encode() + b'A0SL8WDU2DS').hexdigest()
        result = battle.end(self.save, f(1, report) + f(2, signature), self.c, self.catalog)
        self.assertEqual(result[2], 0)
        after = trained()
        self.assertEqual(after[101], before[101])
        self.assertGreater(after[201], before[201])

    def test_all_76_main_story_presets_match_slot_limits(self):
        rows = [r for r in battle.main_catalog()['stages'].values() if 'trial' in r]
        self.assertEqual(len(rows), 76)
        self.assertEqual(sum(bool(r['trial']['allowedPlayerAvatar']) for r in rows), 14)
        self.assertEqual({i for r in rows for i in r['trial']['avatarList']}, set(battle.STORY_TRIAL_AVATARS))
        for row in rows:
            samples = row['trial']['avatarList']
            ids = [battle.STORY_TRIAL_AVATARS[i] for i in samples]
            self.assertEqual(len(set(ids)), len(samples))
            self.assertLessEqual(len(ids) + row['trial']['allowedPlayerAvatar'], 3)
            self.assertEqual(battle._story_roster(row, ids, []), ([], samples))
            self.assertEqual(battle._story_roster(row, [], samples), ([], samples))
            self.assertIsNone(battle._story_roster(row, ids[:-1], []))

    def test_projection_and_entry_on_difficulty_changes(self):
        self.seed(10205)
        self.assertNotIn(11001, self.snapshot()[0])
        self.assertNotIn(20101, self.visible())
        self.start(20101, 2)
        self.complete_stage(10206)
        self.assertIn(11001, self.snapshot()[0])
        self.assertIn(20101, self.visible())
        self.complete_stage(20101)
        self.assertNotIn(12001, self.snapshot()[0])
        self.start(30101, 2)
        self.seed(20220)
        self.start(30101, 2)
        self.seed(20101, 20220)
        self.assertIn(12001, self.snapshot()[0])
        self.complete_stage(30101)
        self.assertNotIn(30103, self.visible())
        self.start(30103, 2)
        self.complete_stage(20103)
        self.save = game29.Save(self.path)
        self.assertIn(30103, self.visible())
        self.start(30103)
        self.start(30102, 2)
        self.assertEqual(self.save.reload()['stage_runtime']['active']['stage_id'], 30103)

    def test_locked_saved_rows_and_legacy_replay(self):
        self.seed(10101, 10434)
        s = self.save.reload()
        s['finished_chapter_list'] = [1,2,4]
        s['stages'] += [dict(id=i, progress=0, is_done=True, enter_times=1,
                             challenge_index_list=[0,1,2]) for i in (10301, 10704, 20101, 30101)]
        self.save.commit()
        self.assertEqual(self.save.reload()['finished_chapter_list'], [4])
        self.assertTrue({10434,10501,10801,10901,11001,11101} <= self.visible())
        self.start(10434)
        before = self.path.read_bytes()
        for sid in (10301,10704,20101,30101):
            self.assertFalse(self.visible(sid))
            self.start(sid, 2)
        self.assertEqual(battle.reset_enter_times(self.save, self.c.field(1,20101),
                                                 self.c, self.catalog)[2], 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.seed(10101, level=28)
        self.start(10801, 3)
        self.assertNotIn(10801, self.visible())

    def test_outdated_active_cannot_win_or_spend(self):
        self.seed(10218)
        f = self.c.field
        key = self.c.decode(self.start(10301))[6][0]
        self.seed(10101)
        report = f(1,10301)+f(2,1)
        signature = hashlib.sha256(report+key+b'A0SL8WDU2DS').hexdigest()
        before = self.path.read_bytes()
        self.assertEqual(battle.end(self.save, f(1,report)+f(2,signature), self.c, self.catalog)[2], 2)
        self.assertEqual(battle.revive(self.save, b'', self.c, self.catalog)[2], 4)
        self.assertEqual(self.path.read_bytes(), before)

    def test_medals_separate_by_mode_and_claim_once(self):
        f = self.c.field
        self.seed(10707, 20703)
        def claim(diff, idx):
            return battle.take_act_challenge_reward(
                self.save, f(1,702)+f(2,diff)+f(3,idx), self.c, self.catalog)[2]
        self.assertEqual(claim(3,1), 3)
        for idx in (1,2,3):
            self.assertEqual(claim(2,idx), 0)
        self.save = game29.Save(self.path)
        self.assertEqual(claim(2,3), 2)
        self.assertEqual(claim(1,3), 0)
        rows = [dict(id=30703, progress=1, challenge_index_list=[0,0,5,-1]),
                dict(id=30703, progress=1, challenge_index_list=[0]),
                dict(id=20703, progress=0, challenge_index_list=[0,1,2])]
        progress = battle.MainProgress(dict(main=dict(level=80), stages=rows))
        self.assertEqual((progress.act_stars(702,3), progress.act_stars(702,2)), (1,0))

