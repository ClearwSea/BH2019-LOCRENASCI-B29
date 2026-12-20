"""Open world, key inventory, reset receipts and rollover checks."""
from copy import deepcopy
from unittest.mock import patch

from modules29 import home_full, mecha, openworld as ow
from test_battle132 import CampaignCase, f, fields


class World133(CampaignCase):
    def setUp(self):
        super().setUp()
        state = self.save.reload()
        world = ow._ensure_ow(state)
        ow._sync_map2_prereq(world, state)
        self.save.commit()

    def denied(self, cmd, body):
        before = self.path.read_bytes()
        self.send(cmd, body, 1)
        self.assertEqual(self.path.read_bytes(), before, cmd)
        self.restart()

    def test_roster_and_end_must_match_owned_team(self):
        state = self.save.reload()
        state["avatars"].append(dict(id=201, star=0, fragment=5, level=1))
        self.save.commit()
        for ids in ([], [201], [101, 101], [101, 102, 103, 104], [9999]):
            self.denied(513, b"".join(f(1, aid) for aid in ids) + f(2, 101) + f(3, 1))
        self.send(513, fields(101, 101, 1))
        self.denied(515, f(1, 1) + f(4, fields(201, 80)) + f(6, 1))
        self.send(515, f(1, 1) + f(4, fields(101, 80)) + f(6, 1))
        self.assertEqual(self.restart()["openworld"]["maps"]["1"]["stage_avatars"][0]["hp_percent"], 80)

    def test_both_resets_invalidate_kills_not_pending_rewards(self):
        target = fields(1, 125)
        for cmd, body in [(1728, target), (594, fields(125))]:
            self.send(1712, target)
            self.denied(1714, fields(1))
            self.send(1714, fields(1, 0, 45))
            self.denied(cmd, body)
            start = self.restart()["main"]["hcoin"]
            self.send(1718, target)
            self.denied(1718, target)
            self.send(cmd, body)
            self.denied(1718, target)
            self.denied(1714, fields(1, 0, 45))
            state = self.restart()
            self.assertEqual(state["main"]["hcoin"], start + 20)
            hunt = state["openworld"]["maps"]["1"]["boss_hunt"]
            self.assertNotIn(125, hunt["killed_boss_id_list"])
            boss = next(b for b in hunt["boss_list"] if b["boss_id"] == 125)
            self.assertEqual((boss["left_hp"], boss["min_kill_time"]), (30000, 0))
        self.denied(594, fields(99999))
        self.denied(1728, fields(3, 125))
        self.denied(1712, fields(1, 99999))

    def test_legacy_stale_kill_and_map_selection(self):
        state = self.save.reload()
        world = state["openworld"]
        for ms in world["maps"].values():
            ms["boss_hunt"]["killed_boss_id_list"] = [125]
        ow._set_active_map(world, 2)
        self.save.commit()
        self.denied(1718, fields(1, 125))
        self.send(1712, fields(2, 125))
        self.send(1714, fields(2, 100, 15))
        self.send(594, fields(125))
        world = self.restart()["openworld"]
        for ms in world["maps"].values():
            self.assertEqual(ms["boss_hunt"]["killed_boss_id_list"], [])
        self.assertEqual(world["maps"]["2"]["boss_hunt"]["boss_list"][0]["left_hp"], 30000)

    def test_partial_hunt_migration_and_duplicate_level_reset(self):
        state = self.save.reload()
        hunt = state["openworld"]["maps"]["1"]["boss_hunt"]
        hunt.pop("killed_boss_id_list")
        state["openworld"]["maps"]["2"]["boss_hunt"] = {"cur_boss_id": 125}
        hunt["boss_list"][0]["boss_level"] = 10
        self.save.commit()
        for new_level in (7, 4, 3):
            self.send(1712, fields(1, 125))
            self.send(1714, fields(1, 100, 12))
            for _ in range(2):
                self.assertEqual(self.send(594, fields(125))[3], [new_level])
                self.restart()
        self.assertIn("boss_list", self.restart()["openworld"]["maps"]["2"]["boss_hunt"])

    def test_offer_reset_keeps_finished_and_pending_rewards(self):
        mid = fields(1)
        self.send(525, mid)
        qid = ow.ow_catalog()["quest_levels"]["1"]["10"]["key_quest_id"]
        req = fields(1, qid)
        self.send(529, req)
        self.send(539, req)
        ow.gm_apply(self.save.reload(), "ow_reset_quests", 1)
        self.save.commit()
        self.restart()
        self.assertIn(2, self.send(533, req))
        self.assertNotIn(2, self.send(533, req))
        self.assertEqual(self.send(614, mid)[3], [10])
        self.restart()
        self.denied(614, mid)

    def test_reset_scope_and_prerequisite(self):
        state = self.save.reload()
        ow._set_active_map(state["openworld"], 2)
        world = state["openworld"]
        for ms in world["maps"].values():
            ms["finished_events"] = [77]
        world["mecha_defense"]["left_enter_times"] = 1
        world["cooks"] = {"1010": 1}
        m2 = deepcopy(world["maps"]["2"])
        ow.gm_apply(state, "ow_reset_quests", 1)
        self.assertEqual(world["maps"]["1"]["finished_events"], [])
        self.assertEqual(world["maps"]["2"], m2)
        self.assertEqual(world["mecha_defense"]["left_enter_times"], 1)
        self.assertEqual(world["cooks"], {"1010": 1})
        ow.gm_apply(state, "ow_reset_quests", True)
        self.assertEqual(world["maps"]["2"]["finished_events"], [])
        world["maps"]["2"]["tech_level"] = 8
        ow.gm_apply(state, "ow_reset_map", 1)
        self.assertFalse(ow._unlocked(state, 2))
        self.assertEqual(world["active_map_id"], 0)
        self.assertEqual(world["maps"]["2"]["tech_level"], 8)
        ow.gm_apply(state, "ow_reset_map", 2)
        self.save.commit()
        state = self.restart()
        self.assertFalse(ow._unlocked(state, 2))
        hq = state["openworld"]["maps"]["2"]
        self.assertEqual((hq["tech_level"], hq["tech_skill_point"]), (1, 1))
        with self.assertRaises(ValueError):
            ow.gm_apply(state, "ow_reset_map", True)

    def test_key_offers_all_40_levels(self):
        for mid in (1, 2):
            ms = self.save.reload()["openworld"]["maps"][str(mid)]
            paid = ms["claimed_key_quest_levels"] = []
            for level in range(10, 30):
                ms["quest_level"] = level
                pool = ow._offers(ms, True)
                expected = ow.ow_catalog()["quest_levels"][str(mid)][str(level)]["key_quest_id"]
                self.assertIn(expected, [r["id"] for r in pool])
                self.assertEqual(len({r["id"] for r in pool}), 5)
                self.assertEqual(ow._offers(ms), pool)
                paid.append(level)

    def test_manufacturing_families_and_teams(self):
        state = self.save.reload()
        state["materials"] = [{"id": 5400, "num": 56}]
        state["openworld"]["maps"]["2"]["tech_level"] = 15
        self.save.commit()
        pools = {}
        for paper, size in [(1, 40), (3, 28), (4, 24), (5, 28)]:
            with patch.object(ow.random, "choice", side_effect=lambda pool: pool[0]) as pick:
                uid = self.send(1643, fields(paper))[2][0]
            ids = {m["id"] for m in pick.call_args.args[0]}
            self.assertEqual(len(ids), size)
            self.assertEqual({mecha.RECIPES[i][0] for i in ids}, mecha.PAPER_FAMILIES[paper])
            pools[paper] = ids
        self.assertTrue(pools[4].isdisjoint(pools[5]))
        self.assertIn(340105, pools[3])
        self.assertNotIn(340105, pools[1])
        self.assertEqual(self.restart()["materials"][0]["num"], 0)
        valid = fields(1, uid)
        for body in (fields(3, valid), fields(0, fields(6, uid)), fields(1, fields(2, 5)),
                     fields(0, valid) + f(2, fields(2, uid)), fields(2, valid) + f(2, fields(1, 0))):
            self.denied(1621, body)
        self.send(1621, fields(2, valid, 1))
        self.assertEqual(self.restart()["openworld"]["cur_mecha_team_index"], 2)

    def test_cook_full_price_daily_and_reload(self):
        req = fields(1004, 101, 1)
        state = self.save.reload()
        state["materials"] = [dict(id=5567, num=4), dict(id=4, num=299)]
        self.save.commit()
        self.denied(543, req)
        state = self.save.reload()
        state["materials"][1]["num"] = 600
        self.save.commit()
        self.denied(543, fields(1004, 201, 1))
        self.send(543, req)
        self.denied(543, req)
        self.assertEqual([m["num"] for m in self.restart()["materials"]], [2, 300])
        with patch.object(ow.time, "time", return_value=ow.time.time() + 86400):
            self.send(543, req)
        self.denied(543, req)
        self.assertEqual([m["num"] for m in self.restart()["materials"]], [0, 0])

    def test_grand_key_materials_sync_and_skill_batch(self):
        self.denied(861, fields(10))
        self.denied(857, fields(201))
        state = self.save.reload()
        state["materials"] = [dict(id=5560, num=100)]
        for i, wid in enumerate((20590, 20640, 20641)):
            state["weapons"].append(dict(id=wid, unique_id=90000+i, level=30, exp=0, is_protected=False))
        self.save.commit()
        self.denied(853, fields(201))
        self.denied(857, fields(202))
        state = self.save.reload()
        state["weapons"].append(dict(id=21001, unique_id=90003, level=30, exp=0, is_protected=False))
        state["materials"] += [dict(id=5561, num=40), dict(id=7244, num=99)]
        self.save.commit()
        self.send(857, fields(202))
        self.denied(857, fields(202))
        act = f(1, fields(201, 20103, 3))
        self.denied(859, act)
        for kid in (201, 202):
            for level in (2, 3):
                self.assertEqual(self.send(853, fields(kid))[3][0], level)
        self.assertEqual([m["num"] for m in self.restart()["materials"]], [0, 0, 99])
        self.denied(859, f(1, fields(201, 20203, 3)))
        self.denied(859, f(1, fields(201, 20101, 3)))
        self.denied(859, act + act)
        self.denied(859, act + f(1, fields(202, 20203, 3)))
        self.send(859, act)
        self.restart()
        self.send(859, act)
        self.assertEqual(self.restart()["materials"][-1]["num"], 49)
        self.denied(859, f(1, fields(202, 20203, 3)))
        self.denied(855, f(1, 201) + f(1, 999))
        end = next(k["end_time"] for k in self.restart()["grand_keys"] if k["id"] == 201)
        with patch("time.time", return_value=end):
            self.send(606, fields(201))
            expired = next(k for k in self.restart()["grand_keys"] if k["id"] == 201)
            self.assertEqual((expired["skill"], expired["end_time"]), (None, 0))

    def test_grand_key_all_upgrade_thresholds(self):
        for kid, wid in [(201, 20594), (202, 20644), (203, 29004)]:
            state = self.save.reload()
            state["weapons"].append(dict(id=wid, unique_id=90000+kid, level=50, exp=0, is_protected=False))
            rows = home_full.GRANDKEY_CATALOG["levels"][str(kid)]
            costs = {}
            for level in range(2, 9):
                for mat, num in rows[str(level)]["materials"]:
                    costs[mat] = costs.get(mat, 0) + num
            state["materials"] = [dict(id=m, num=n) for m, n in costs.items()]
            self.save.commit()
            for level in range(2, 9):
                self.assertEqual(self.send(853, fields(kid))[3], [level])
            self.denied(853, fields(kid))
            self.assertFalse(any(m["num"] for m in self.restart()["materials"]))


class Base133(CampaignCase):
    @patch("modules29.home.time.time", return_value=1800000000)
    def test_collect_full_partial_fraction_and_restart(self, clock):
        state = self.save.reload()
        state["main"]["scoin"] = 100_000_000
        state["island"] = dict(cabin_levels={"3": 2}, collect_started_at=int(clock()) - 3600,
                               collect_saved_units=593)
        self.save.commit()
        total = self.send(183)[2][0]
        self.assertEqual(total, 290)
        before = self.path.read_bytes()
        self.send(181, expected=1)
        self.assertEqual(self.path.read_bytes(), before)
        state = self.restart()
        state["main"]["scoin"] -= 9
        self.save.commit()
        self.assertEqual(self.send(181)[2], [9])
        state = self.restart()
        self.assertEqual(state["island"]["collect_saved_units"], (total - 9) * 3600 + 593)
        self.assertEqual(state["main"]["scoin"], 100_000_000)
        self.assertEqual(state["story_mission_events"]["52:0"], 1)
        state["main"]["scoin"] -= total
        self.save.commit()
        self.assertEqual(self.send(181)[2], [total - 9])
        self.assertEqual(self.restart()["island"]["collect_saved_units"], 593)
        self.send(181, expected=1)

    def test_legacy_power_recovery_and_venture_clock(self):
        state = self.save.reload()
        state.setdefault("dormitory", {})["power"] = 1
        state["island"] = {"venture_refresh_times": 2}
        self.save.commit()
        start = 1800000000
        for elapsed, power, times in [(0, 1, 2), (1800, 3, 2), (-86400, 3, 2), (1800, 3, 2), (86400, None, 0)]:
            with patch("modules29.home.time.time", return_value=start + elapsed):
                self.send(701, fields(2))
                self.send(168)
                state = self.restart()
                if power is not None:
                    self.assertEqual(state["dormitory"]["power"], power)
                self.assertEqual(state["island"]["venture_refresh_times"], times)

    def test_training_cabin_caps_preserve_high_legacy_levels(self):
        for kind in (2, 6, 7, 8, 9, 10):
            key = str(kind)
            for level in (20, 25):
                self.save.reload()["island"] = dict(cabin_levels={key: level}, cabin_extends={key: 4})
                self.save.commit()
                before = self.path.read_bytes()
                self.send(158, fields(kind), 1)
                self.send(160, fields(kind), 1)
                self.assertEqual(self.path.read_bytes(), before)
                self.assertEqual(self.restart()["island"]["cabin_levels"][key], level)
