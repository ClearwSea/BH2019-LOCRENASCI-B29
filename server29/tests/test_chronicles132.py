"""Play the six Chronicles lines without buying attempts or resetting progress."""
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

from test_battle132 import CampaignCase, f, fields, report
from test_story_missions import story_entry
from game29 import CODEC as c
from modules29 import (battle_stage, chronicle_missions as missions, core_login,
                       extra_story, local_modes, onboarding, presets_gm, shop_supply)


class Chronicles132(CampaignCase):
    def setUp(self):
        super().setUp()
        now = datetime(2026, 12, 16, 3, 59, tzinfo=local_modes.ZONE)
        self.clock = self.enterContext(patch('time.time', return_value=int(now.timestamp())))
        self.rows = list(extra_story.extra_catalog()['stages'].values())
        self.save.data['main']['stamina'] = 16000
        self.save.commit()

    def victory(self, row, aid):
        start = self.send(43, story_entry(c, row['levelId'], aid))
        xp = row['avatarExpReward']
        if xp > row['maxAvatarExpReward'] > 0:
            before = self.path.read_bytes()
            for invalid in (xp - 1, xp + 1):
                self.send(45, report(start, f(4, invalid)), 3)
                self.assertEqual(self.path.read_bytes(), before)
        criteria = b''.join(f(6, i) for i in range(row['challengeCount'])) + f(12, 5000) + f(15, 0)
        req = report(start, f(4, xp) + criteria)
        reply = self.send(45, req)
        self.assertEqual(reply[4], [xp])
        before = self.path.read_bytes()
        self.assertEqual(self.send(45, req), reply)
        self.assertEqual(self.path.read_bytes(), before)

    def test_six_lines_107_stages_97_objectives_over_five_days(self):
        # High-level fixture with stamina and the two required extra suits.
        # No Chronicle clears or objectives are injected.
        for aid in (301, 601):
            onboarding.recruit(self.save.data, next(r for r in shop_supply.AVATARS.values() if r['avatar'] == aid))
        self.save.commit()
        self.assertEqual(sum(missions.progress(self.save.data).values()), 0)
        self.assertEqual(len(self.rows), 107)
        self.assertEqual(sum(r['isChallenge'] for r in self.rows), 38)
        self.assertEqual(sum(r['avatarExpReward'] > r['maxAvatarExpReward'] > 0 for r in self.rows), 12)
        targets = {missions.GROUPS[r['group']]['chapterId']: r for r in missions.ROWS.values()
                   if r['way'] in (51, 148)}
        self.assertEqual(set(targets), set(range(102, 113, 2)))
        wins = 0
        for day in range(5):
            if day:
                self.clock.return_value += 60 if day == 1 else 86400
                self.restart()
            for chapter in range(101, 113):
                rows = [r for r in self.rows if r['chapterId'] == chapter]
                if chapter not in targets:
                    if not day:
                        for row in rows:
                            self.victory(row, 101)
                            wins += 1
                    continue
                task = targets[chapter]
                aid = task['args'][0] if task['args'] else 101
                if not day:
                    self.send(604, fields(chapter, 1))
                remaining = task['target'] - missions.progress(self.save.reload())[task['id']]
                for row in rows:
                    for _ in range(min(remaining, row['enterTimes'])):
                        self.victory(row, aid)
                        wins += 1
                        remaining -= 1
                if not day:
                    for row in rows:
                        self.begin(row['levelId'], aid, expected=7)
                    self.send(907, fields(chapter, 1), 5)
            if not day:
                self.assertEqual(wins, 183)
                self.assertEqual([r['target'] - missions.progress(self.save.data)[r['id']]
                                  for _, r in sorted(targets.items())], [6, 16, 38, 6, 18, 12])
        self.assertEqual(wins, 279)
        progress = missions.progress(self.restart())
        self.assertEqual(len(progress), 97)
        self.assertEqual(progress, {mid: r['target'] for mid, r in missions.ROWS.items()})
        self.assertEqual(len(extra_story.eligible_stage_ids(self.save.data)), 107)
        for mid in progress:
            self.send(114, fields(mid))
        lines = {line['challengeChapterId']: line['lineId'] for line in extra_story.extra_catalog()['lines']}
        for cid, task in targets.items():
            self.send(936, fields(lines[cid]))
            self.send(907, fields(cid, 1))
            self.restart()
            before = self.path.read_bytes()
            self.send(907, fields(cid, 1), 6)
            self.send(237, fields(task['group']), 4)
            self.send(936, fields(lines[cid]), 3)
            self.assertEqual(self.path.read_bytes(), before)
        state = self.restart()
        self.assertEqual(len(state['extra_story_state']['taken_challenge_chapter_rewards']), 6)
        self.assertTrue(set(progress) <= set(state['mission_claims']))
        before = self.path.read_bytes()
        for mid in progress:
            self.send(114, fields(mid), 3)
        self.assertEqual(self.path.read_bytes(), before)

    def test_reset_releases_locks_without_spending_or_relocking_other_lines(self):
        state = self.save.data
        state.setdefault('local_snapshots', {})['extra_story_challenge_modes'] = {
            '112': dict(choose_difficulty=1), '102': dict(choose_difficulty=0)}
        self.save.commit()
        self.assertEqual(self.query(602, fields(112))[2], [1])
        for cid in range(102, 112, 2):
            for row in self.rows:
                if row['chapterId'] == cid - 1:
                    self.victory(row, 101)
            self.send(604, fields(cid, 1))
            for row in self.rows:
                if row['chapterId'] == cid:
                    self.victory(row, 101)
            next_sid = next(r['levelId'] for r in self.rows if r['chapterId'] == cid + 1)
            state = self.restart()
            before = deepcopy(state['stages'])
            progress = missions.progress(state)
            self.assertIn(next_sid, extra_story.eligible_stage_ids(state))
            self.assertEqual(self.query(602, fields(cid))[2], [1])
            self.send(604, fields(cid, 0))
            self.send(604, fields(cid, 0), 4)
            state = self.restart()
            self.assertEqual(self.save.data['extra_story_challenge_runtime'][str(cid)]['choose_difficulty'], 0)
            self.assertEqual(self.query(602, fields(cid))[2], [1])
            self.assertEqual(state['stages'], before)
            self.assertEqual(missions.progress(state), progress)
            self.assertFalse(extra_story.bound_equipment_ids(state))
            self.assertIn(next_sid, extra_story.eligible_stage_ids(state))
        self.assertEqual(self.query(602, fields(112))[2], [1])

    def test_legacy_challenge_refresh_boundary_preserves_bindings_stars_and_counters(self):
        sid = 214701
        row = battle_stage.stage_config(sid)
        state = self.save.data
        state['main']['hcoin'] = 1000
        state['stages'].append(dict(id=214613, progress=1))
        self.save.commit()
        self.send(604, fields(102, 1))
        for _ in range(3):
            self.victory(row, 101)
        state = self.save.reload()
        state.pop('stage_daily_runtime')
        state['local_snapshots'] = {'extra_story_challenge_modes': {'102': dict(choose_difficulty=0)}}
        self.save.commit()
        self.assertEqual(self.query(602, fields(102))[2], [1])
        self.begin(sid, expected=7)
        before = self.path.read_bytes()
        for _ in range(2):
            self.send(108, fields(sid), 4)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(self.stage(sid)['enter_times'], 3)
        locks = self.save.data['extra_story_challenge_runtime']
        self.clock.return_value += 60
        core_login.stage_data(self.save, fields(sid), c)
        self.assertEqual(self.stage(sid)['enter_times'], 0)
        self.assertEqual(self.stage(sid)['challenge_index_list'], [0, 1, 2])
        self.assertEqual(self.restart()['extra_story_challenge_runtime'], locks)
        self.assertEqual(missions.progress(self.save.data)[66010], 3)
        balance = self.save.data['main']['hcoin']
        self.victory(row, 101)
        self.assertEqual(self.stage(sid)['enter_times'], 1)
        self.assertEqual(missions.progress(self.save.data)[66010], 4)
        self.assertEqual(self.save.data['main']['hcoin'], balance)
        self.send(604, fields(102, 0))
        self.assertEqual(self.query(602, fields(102))[2], [0])
        self.assertNotIn('102', self.restart()['local_snapshots']['extra_story_challenge_modes'])

    def test_area_rejects_fourth_suit_but_accepts_existing_members_and_exp_cap(self):
        presets_gm.apply_full_preset(self.save)
        state = self.save.reload()
        state['stages'].append(dict(id=214816, progress=1))
        self.save.commit()
        self.send(604, fields(108, 1))
        entry = self.begin(214821, 101, 102, 103)
        self.assertEqual(self.send(45, report(entry, f(4, 50)))[4], [75])
        self.restart()
        before = self.path.read_bytes()
        self.begin(214821, 104, expected=5)
        self.begin(214822, 102, 104, expected=5)
        self.assertEqual(self.path.read_bytes(), before)
        self.victory(battle_stage.stage_config(214821), 102)
        self.send(604, fields(108, 0))
        self.send(604, fields(108, 1))
        self.assertEqual(self.stage(214821)['enter_times'], 2)
        self.victory(battle_stage.stage_config(214821), 104)
        self.begin(214821, 104, expected=7)
