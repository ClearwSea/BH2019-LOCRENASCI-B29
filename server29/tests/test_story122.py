"""Offline hard/nightmare training routes and act receipts."""
import unittest
from unittest.mock import patch

import game29
import test_story_missions as legacy
from modules29 import battle_stage as battle


class TrainingSupply(unittest.TestCase):
    setUp = legacy.StoryMissionsTests.setUp

    def plan(self, sid, first=True):
        return battle._build_drop_plan(sid, first, self.catalog, main_story=True)

    def test_first_clear_budget_and_display_scope(self):
        stages = battle.main_catalog()['stages']
        self.assertEqual(len(stages), 628)
        shards = 0
        for row in stages.values():
            sid = row['levelId']
            display, first = self.catalog['stage_drop_display'].get(sid, ([], []))
            plan = self.plan(sid)
            allowed = set(display) | {i for i, _, _ in first}
            self.assertTrue(all(d['item_id'] in allowed for d in plan), sid)
            if row['difficulty'] == 1:
                self.assertEqual([(d['item_id'], d['num']) for d in plan],
                                 [(i, n) for i, _, n in first if battle._classify_item(i)], sid)
            if row['difficulty'] == 2:
                shards += sum(d['num'] for d in plan if d['item_id'] == 10302)
        self.assertEqual(shards, 24)
        self.assertEqual({d['item_id']: d['num'] for d in self.plan(20131)},
                         {4002: 1, 3000: 11, 10302: 12, 10102: 1})

    def test_empty_draw_guarantees_only_on_win(self):
        with patch.object(battle.secrets, 'randbelow', return_value=99):
            self.assertEqual(self.plan(10101, False), [])
            for sid, quantity in ((20131, 1), (30430, 2)):
                active = dict(drop_plan=self.plan(sid, False))
                settle = battle._planned_drop_settlement
                self.assertEqual(settle(active, [], won=False), [])
                self.assertEqual(settle(active, [], won=True),
                                 [dict(item_id=10302, level=1, num=quantity)])

    def test_optional_pickup_and_existing_save_plan(self):
        with patch.object(battle.secrets, 'randbelow', side_effect=[0, 2]):
            plan = self.plan(20131, False)
        active = dict(drop_plan=plan)
        settle = battle._planned_drop_settlement
        self.assertEqual(settle(active, [], won=True)[0]['num'], 1)
        self.assertEqual(settle(active, plan, won=True)[0]['num'], 2)
        with self.assertRaises(ValueError):
            settle(active, plan + plan, won=True)
        self.assertEqual(settle(dict(drop_plan=plan[:1]), [], won=True), [])

    def test_act_supply_capacity_retry_and_restart(self):
        f = self.c.field
        def claim():
            return battle.take_act_challenge_reward(
                self.save, f(1, 301) + f(2, 3) + f(3, 3), self.c, self.catalog)[2]
        self.assertEqual(claim(), 3)
        state = self.save.data
        state['main']['level'] = 80
        points = state['main'].get('skill_point', 0)
        state['stages'] = [
            dict(id=r['levelId'], progress=r['maxProgress'],
                 challenge_index_list=list(range(r['challengeCount'])))
            for r in battle.main_catalog()['stages'].values()
            if r['actId'] == 301 and r['difficulty'] == 3]
        state['materials'] = [dict(id=6001, num=999)]
        self.save.commit()
        before = self.path.read_bytes()
        self.assertEqual(claim(), 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.save.data['materials'][0]['num'] -= 1
        self.save.commit()
        self.assertEqual(claim(), 0)
        self.save = game29.Save(self.path)
        self.assertEqual(claim(), 2)
        state = self.save.reload()
        self.assertEqual(state['main']['skill_point'], points + 3)
        mats = {r['id']: r['num'] for r in state['materials']}
        self.assertEqual((mats[6001], mats[2008]), (999, 5))

