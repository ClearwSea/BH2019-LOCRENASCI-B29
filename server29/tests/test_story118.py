"""Offline story pacing: thresholds, training, first-win rebates and retries."""
from copy import deepcopy
import hashlib
import unittest
from unittest.mock import patch

import game29
import story_route_audit as audit
from modules29 import battle_stage as battle, core_login, resource_recovery as recovery


class StoryEconomy(unittest.TestCase):
    setUp = audit.StoryMissionsTests.setUp
    complete_stage = audit.StoryMissionsTests.complete_stage

    def test_normal_route_without_claim_replay_or_clock_advance(self):
        catalog = battle.main_catalog()
        with patch.object(recovery, 'clock', return_value=recovery.clock()):
            for chapter in catalog['chapters']:
                for sid in audit.route(catalog['stages'], chapter):
                    lead = self.save.reload()['avatars'][0]
                    training = (lead['level'], lead['exp'])
                    self.complete_stage(sid)
                    if catalog['stages'][str(sid)].get('trial'):
                        # The automated route uses the preset alone. A loaned
                        # White Comet must not train the player's own copy.
                        after = self.save.reload()['avatars'][0]
                        self.assertEqual((after['level'], after['exp']), training, sid)
                self.save = game29.Save(self.path)
                core_login.main_data(self.save, b'', self.c)
                state = self.save.reload()
                self.assertIn(chapter['chapterId'], state['finished_chapter_list'])
            self.assertFalse(state.get('mission_claims'))
            self.assertEqual(state['main']['level'], 41)
            self.assertEqual(state['avatars'][0]['level'], 35)
            self.assertEqual(state['main']['stamina'], 447)

    def test_old_progress_gap_and_single_catchup(self):
        s = self.save.data
        s['main'].update(level=17, exp=0, stamina=100)
        s['stages'] = [dict(id=i, progress=1) for i in range(10101,10116)]
        s['stages'] += [dict(id=i, progress=1) for i in range(10201,10219) if i != 10213]
        s['stages'].append(dict(id=10801, progress=1))
        self.save.commit()
        core_login.main_data(self.save, b'', self.c)
        self.assertEqual(self.save.reload()['main']['level'], 17)
        self.save.data['stages'].append(dict(id=10213, progress=1))
        self.save.commit()
        core_login.main_data(self.save, b'', self.c)
        paid = self.save.reload()
        self.assertEqual((paid['main']['level'],paid['main']['exp']), (21,0))
        self.assertEqual(paid['main']['stamina'], 280)
        self.assertFalse(paid.get('mission_claims'))
        self.save = game29.Save(self.path)
        core_login.main_data(self.save, b'', self.c)
        self.assertEqual(self.save.reload()['main'], paid['main'])

    def test_difficulty_curves_are_independent_of_medal_stages(self):
        rows = list(battle.main_catalog()['stages'].values())
        for mode, goal in ((2,60), (3,76)):
            s = dict(main=dict(level=41, exp=0), stages=[])
            for row in sorted(rows, key=lambda r: r['unlockPlayerLevel']):
                if row['difficulty'] != mode or row['unlockStarNum']:
                    continue
                self.assertGreaterEqual(s['main']['level'], row['unlockPlayerLevel'])
                s['stages'].append(dict(id=row['levelId'], progress=1))
                battle.story_exp_floor(s)
                self.assertEqual(battle.story_exp_floor(s), 0)
            self.assertEqual(s['main']['level'], goal)
            before = deepcopy(s['main'])
            s['stages'] *= 2
            self.assertEqual(battle.story_exp_floor(s), 0)
            self.assertEqual(s['main'], before)

    def test_rebate_retry_daily_credit_and_training(self):
        s = self.save.data
        s['main'].update(level=60, stamina=300)
        s['stages'] = [dict(id=i, progress=1) for i in (10205,10206,20220)]
        self.save.commit()
        spent = 0
        for sid, rate in ((20101,4), (30101,6)):
            cfg = battle.stage_config(sid)
            for first in (True,False):
                before = self.save.reload()['main']['stamina']
                body, wire = self.complete_stage(sid)
                receipt = self.save.reload()['stage_runtime']['settlements'][-1]
                cost = cfg['staminaCost']
                refund = cost//2 if first else 0
                self.assertEqual((receipt['stamina_spent'],receipt['stamina_refund']), (cost,refund))
                self.assertEqual(self.save.data['main']['stamina'], before-cost+refund)
                spent += cost
                self.assertEqual(self.save.data['daily_runtime']['progress']['37023'], spent)
                self.assertEqual(self.c.decode(wire)[4], [cfg['avatarExpReward']*(rate if first else 1)])
                self.assertEqual(self.c.decode(wire)[5], [cfg['scoinReward']*(2 if first else 1)])
                self.save = game29.Save(self.path)
                before_retry = self.path.read_bytes()
                self.assertEqual(battle.end(self.save,body,self.c,self.catalog), (46,wire,0))
                self.assertEqual(self.path.read_bytes(),before_retry)

    def test_failed_battle_and_rejected_report_keep_first_win(self):
        s = self.save.data
        s['main'].update(level=60, stamina=12)
        s['stages'] = [dict(id=i, progress=1) for i in (10205,10206)]
        self.save.commit()
        f = self.c.field
        key = self.c.decode(battle.begin(self.save,f(1,20101)+f(2,101),self.c,self.catalog)[1])[6][0]
        def submit(status, extra=b''):
            report = f(1,20101)+f(2,status)+extra
            sign = hashlib.sha256(report+key+b'A0SL8WDU2DS').hexdigest()
            return battle.end(self.save,f(1,report)+f(2,sign),self.c,self.catalog)[2]
        before = self.path.read_bytes()
        self.assertEqual(submit(1,f(5,999999)),3)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(submit(3),0)
        self.assertEqual(self.save.reload()['main']['stamina'],12)
        self.complete_stage(20101)
        self.assertEqual(self.save.reload()['main']['stamina'],6)
        self.assertEqual(battle.begin(self.save,f(1,20101)+f(2,101),self.c,self.catalog)[2],4)

    def test_repeat_draw_all_rolls(self):
        outcomes = []
        for roll in range(100):
            with patch.object(battle.secrets, 'randbelow', side_effect=[roll,0]):
                drop = battle._draw_main_story_repeat([4001,30001])
            outcomes.append(drop[0]['item_id'] if drop else None)
        self.assertEqual([outcomes.count(i) for i in (4001,30001,None)], [74,1,25])

