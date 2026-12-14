"""Reward failures must not persist partial grants or consume claims."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from game29 import CODEC as c
from modules29 import battle_stage, exboss, extra_story, missions_mail, openworld
from test_exboss_peripheral import _make_ctx
from save29 import Save


class RewardAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "save.json"
        self.state = json.loads((ROOT / "fixtures/save_v29_lv80.json").read_text(encoding="utf8"))
        self.catalog = json.loads((ROOT / "fixtures/p1_catalog.json").read_text(encoding="utf8"))
        self.path.write_text(json.dumps(self.state), encoding="utf8")
        self.save = Save(self.path)

    def test_mixed_reward_rolls_back_on_full_equipment(self):
        state = self.save.reload()
        state["main"]["equipment_size_limit"] = len(state["weapons"]) + len(state["stigmata"])
        before = json.dumps(state, sort_keys=True)
        with self.assertRaises(ValueError):
            missions_mail.grant_reward(state, {"scoin": 1, "items": [{"kind": "stigmata", "id": 30004, "count": 1}]}, self.catalog, c)
        self.assertEqual(json.dumps(state, sort_keys=True), before)

    def test_event_at_capacity_and_restart_deduplication(self):
        drop = c.field(1, 30004) + c.field(3, 1)
        req = c.field(1, 81234) + c.field(2, drop) + c.field(3, 1)
        state = self.save.reload()
        state["main"]["equipment_size_limit"] = len(state["weapons"]) + len(state["stigmata"])
        self.save.commit()
        before = Save(self.path).reload()
        self.assertEqual(openworld.take_event_reward(self.save, req, c, self.catalog)[2], 0)
        saved = Save(self.path).reload()
        self.assertEqual(len(saved["stigmata"]), len(before["stigmata"]))
        self.assertNotEqual(openworld.take_event_reward(Save(self.path), req, c, self.catalog)[2], 0)
        self.assertEqual(Save(self.path).reload(), saved)

    def test_extra_story_failed_grant_does_not_mark_claimed(self):
        groups = extra_story.extra_catalog()["achieve_groups"]
        group = next(g for g in groups if int(g["rewardId"]) > 0)
        from modules29 import chronicle_missions as cm
        for i in range(30):
            cm.record_win(self.save.data, 214701 + i % 8, [101], {15: [0]})
        self.save.commit()
        self.assertTrue(cm.complete(self.save.data, group["groupId"]))
        req = c.field(1, int(group["groupId"]))
        before = Save(self.path).reload()
        with patch.object(extra_story, "_grant_catalog_reward", side_effect=ValueError("full")):
            self.assertNotEqual(extra_story.get_achieve_reward(self.save, req, c, self.catalog)[2], 0)
        self.assertEqual(Save(self.path).reload(), before)

    def test_drop_batch_rolls_back_all_items(self):
        state = self.save.reload()
        state["main"]["equipment_size_limit"] = len(state["weapons"]) + len(state["stigmata"])
        before = json.dumps(state, sort_keys=True)
        drops = [{"item_id": 3000, "num": 1}, {"item_id": 30004, "num": 1}, {"item_id": 0, "num": 1}]
        with self.assertRaises(ValueError):
            battle_stage._credit_drops(state, drops, self.catalog, c)
        self.assertEqual(json.dumps(state, sort_keys=True), before)

    def test_exboss_grant_failure_keeps_battle_retryable(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = _make_ctx(Path(td))
            exboss.info(ctx.save, b"", c, ctx.catalog)
            state = ctx.save.reload()
            rt, _, status = exboss._ensure_runtime(state)
            self.assertEqual(status, "ok")
            boss = int(next(iter(rt["bosses"].values()))["boss_id"])
            aid = next(a["id"] for a in state["avatars"] if a.get("star", 0))
            self.assertEqual(exboss.begin(ctx.save, c.field(1, aid) + c.field(2, boss), c, ctx.catalog)[2], 0)
            req = c.field(1, 1) + c.field(4, boss) + c.field(5, 5000)
            before = Save(ctx.save.path).reload()
            with patch.object(exboss.missions_mail, "grant_earned", side_effect=ValueError("full")):
                self.assertNotEqual(exboss.end(ctx.save, req, c, ctx.catalog)[2], 0)
            self.assertEqual(Save(ctx.save.path).reload(), before)
            self.assertEqual(exboss.end(ctx.save, req, c, ctx.catalog)[2], 0)
            after = Save(ctx.save.path).reload()
            self.assertEqual(exboss.end(Save(ctx.save.path), req, c, ctx.catalog)[2], 0)
            self.assertEqual(Save(ctx.save.path).reload(), after)

    def test_key_quest_configured_reward_requires_completion_and_is_idempotent(self):
        state = self.save.reload()
        ms = openworld._map_state(state, 1)
        ms["quest_level"] = 10
        ms["active_quests"] = [{"id": 3001, "status": openworld.QUEST_FINISH}]
        self.save.commit()
        req = c.field(1, 1)
        before = Save(self.path).reload()
        with patch.object(openworld, "_grant_catalog_reward", side_effect=ValueError("full")):
            self.assertNotEqual(openworld.take_key_quest_reward(self.save, req, c, self.catalog)[2], 0)
        self.assertEqual(Save(self.path).reload(), before)
        self.assertEqual(openworld.take_key_quest_reward(self.save, req, c, self.catalog)[2], 0)
        after = Save(self.path).reload()
        self.assertIn(10, after["openworld"]["maps"]["1"]["claimed_key_quest_levels"])
        self.assertNotEqual(openworld.take_key_quest_reward(Save(self.path), req, c, self.catalog)[2], 0)
        self.assertEqual(Save(self.path).reload(), after)

    def test_unimplemented_rating_and_key_reward_fail_without_marking(self):
        before = Save(self.path).reload()
        self.assertNotEqual(openworld.take_boss_rating_reward(self.save, c.field(1, 1) + c.field(2, 1), c, self.catalog)[2], 0)
        self.assertNotEqual(openworld.take_key_quest_reward(self.save, c.field(1, 1), c, self.catalog)[2], 0)
        self.assertEqual(Save(self.path).reload(), before)

if __name__ == "__main__":
    unittest.main()

