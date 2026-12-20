"""Tests for JP 2.9 OpenWorld (Sakura Samsara + Schicksal HQ), peripherals, and GM integration."""

import json
import sys
import threading
import unittest
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import game29
from modules29 import core_login, openworld, router


class DummySave:
    def __init__(self, data: dict):
        self.data = deepcopy(data)
        self.lock = threading.RLock()

    def reload(self):
        return self.data

    def commit(self):
        pass

    def select(self, collection, selectors, key="id"):
        rows = self.data.get(collection, [])
        if not selectors or 0 in selectors:
            return rows
        want = set(selectors)
        return [r for r in rows if r.get(key) in want]


class TestOpenWorld29(unittest.TestCase):
    def setUp(self):
        self.codec = game29.CODEC
        self.catalog = json.loads((ROOT / "fixtures" / "p1_catalog.json").read_text(encoding="utf-8"))
        self.base_state = json.loads((ROOT / "fixtures" / "save_v29_lv80.json").read_text(encoding="utf-8"))
        self.save = DummySave(self.base_state)

    def _call(self, cmd: int, body: bytes = b""):
        res = router.dispatch(cmd, self.save, body, self.codec, self.catalog)
        self.assertIsNotNone(res, f"cmd {cmd} not dispatched")
        return res

    def test_dirac_loadout_full_gear_forms(self):
        state = self.save.data
        state["avatars"] = [{"id": 312, "level": 80, "star": 4}]
        state["weapons"] = [{"unique_id": 163, "id": 20513, "level": 50}]
        state["stigmata"] = [{"unique_id": uid, "id": item, "level": 50}
                             for uid, item in enumerate((30656, 30330, 30664), 164)]
        f = self.codec.field

        def equip(slot, uid):
            return self._call(39, f(1, 312) + f(2, slot) + f(3, uid))[2]

        self.assertEqual(equip(3, 164), 5)
        self.assertEqual(equip(1, 164), 3)
        self.assertEqual(equip(1, 163), 0)
        for slot in (2, 3, 4):
            self.assertEqual(equip(slot, 162 + slot), 0)
        self.assertEqual(equip(2, 165), 4)
        state["weapons"][0]["level"] = 51
        self.assertEqual(equip(1, 163), 5)
        state["weapons"][0]["level"] = 50
        state["avatars"][0]["level"] = 1
        self.assertEqual(equip(1, 163), 6)

    def test_dirac_map_entry_and_stage_are_isolated(self):
        f, decode = self.codec.field, self.codec.decode
        self._call(1051, f(1, 0))
        original = deepcopy(self.save.data)
        cmd, payload, rc = self._call(1053, bytes.fromhex("08ad02"))
        self.assertEqual((cmd, rc), (1054, 0))
        m = decode(payload)
        self.assertEqual((m[2], m[9]), ([301], [1]))
        self.assertNotIn(11, m)
        self.assertNotIn(12, m)
        self.assertEqual(self.save.data, original)
        self.assertNotEqual(self._call(1053, f(1, 302))[2], 0)
        self.assertNotEqual(self._call(1059, f(1, 301))[2], 0)
        for cmd, body, field in [
            (511, f(1, 301), 4),
            (513, f(1, 101) + f(2, 3011), 3),
            (537, f(1, b"DiracTest") + f(5, 301), 2),
            (515, f(1, 1) + f(6, 301), 3),
        ]:
            op, pl, rc = self._call(cmd, body)
            self.assertEqual((op, rc, decode(pl)[field]), (cmd+1, 0, [301]))
        rt = self.save.data["ow_endless_runtime"]
        self.assertEqual(rt["random_seed"], m[5][0])
        self.assertEqual(decode(self._call(1053, f(1, 301))[1])[6], [b"DiracTest"])
        self.assertIsNone(rt["stage_map"]["active_stage"])
        for k, v in self.save.data.items():
            if k != "ow_endless_runtime":
                self.assertEqual(v, original[k])
        rt["begin"] -= 1
        self.assertNotIn(6, decode(self._call(1053, f(1, 301))[1]))

    def test_new_openworld_and_maps(self):
        rsp_cmd, payload, rc = self._call(1051, self.codec.field(1, 0))
        self.assertEqual((rsp_cmd, rc), (1052, 0))
        d = self.codec.decode(payload)
        self.assertEqual(len(d.get(3, [])), 2)  # MapId 1 & 2
        self.assertEqual(len(d.get(10, [])), 2)  # Tech data for MapId 1 & 2

        for mid in (1, 2):
            rcmd, pl, r = self._call(1053, self.codec.field(1, mid))
            self.assertEqual((rcmd, r), (1054, 0))
            md = self.codec.decode(pl)
            self.assertEqual(md[2][0], mid)
            self.assertIn(11, md)  # quest_data
            self.assertIn(12, md)  # tech_data

        # Normal activation must not create Sakura completion receipts.
        self.assertNotEqual(self._call(1059, self.codec.field(1, 2))[2], 0)
        self.assertNotIn(308, self.save.data["openworld"]["finish_story_ids"])
        self.save.data["openworld"]["finish_story_ids"].append(308)
        rcmd, pl, r = self._call(1059, self.codec.field(1, 2))
        self.assertEqual((rcmd, r), (1060, 0))

        # Legacy 501 mirror
        rcmd, pl, r = self._call(501, self.codec.field(1, 0))
        self.assertEqual((rcmd, r), (502, 0))

    def test_story_and_cycle_advance(self):
        for sid in range(101, 111):
            req = self.codec.field(1, sid)
            self.assertEqual(self._call(503, req)[2], 0)
            target = openworld.ow_catalog()["stories"][str(sid)]["max_count"]
            self.assertEqual(self._call(505, req + self.codec.field(2, target))[2], 0)
            self.assertEqual(self._call(507, req)[2], 0)
        self.assertEqual(self._call(503, self.codec.field(1, 111))[2], 0)
        self.assertEqual(self._call(505, self.codec.field(1, 111) + self.codec.field(2, 1))[2], 0)
        rcmd, pl, rc = self._call(507, self.codec.field(1, 111))
        self.assertEqual((rcmd, rc), (508, 0))

        # Cycle should auto-advance to 2
        ow = self.save.reload()["openworld"]
        self.assertIn(111, ow["finish_story_ids"])
        self.assertEqual(ow["maps"]["1"]["cycle"], 2)

        # Story snapshot 1055
        rcmd, pl, rc = self._call(1055)
        self.assertEqual((rcmd, rc), (1056, 0))
        self.assertIn(111, self.codec.decode(pl).get(2, []))

        # Cycle finish reward 541
        rcmd, pl, rc = self._call(541, self.codec.field(1, 1) + self.codec.field(2, 1))
        self.assertEqual((rcmd, rc), (542, 0))
        self.assertEqual(ow["maps"]["1"]["has_take_finish_reward_cycle"], 1)

    def test_stage_spawn_and_event_collection(self):
        self.assertEqual(self._call(511, self.codec.field(1, 1))[2], 0)
        rcmd, pl, rc = self._call(
            513,
            self.codec.field(1, 101) + self.codec.field(2, 101) + self.codec.field(3, 1),
        )
        self.assertEqual((rcmd, rc), (514, 0))

        # Report spawn point
        rcmd, pl, rc = self._call(
            537,
            self.codec.field(1, b"Teleport_3") + self.codec.field(5, 1),
        )
        self.assertEqual((rcmd, rc), (538, 0))
        self.assertEqual(self.save.reload()["openworld"]["maps"]["1"]["spawn_point"], "Teleport_3")

        # Event reward collection
        drop = self.codec.field(1, 3001) + self.codec.field(3, 2)
        rcmd, pl, rc = self._call(
            509,
            self.codec.field(1, 21100) + self.codec.field(2, drop) + self.codec.field(3, 1),
        )
        self.assertEqual((rcmd, rc), (510, 0))
        self.assertIn(21100, self.save.reload()["openworld"]["maps"]["1"]["finished_events"])

        # Stage end
        av = self.codec.field(1, 101) + self.codec.field(2, 85) + self.codec.field(3, 40)
        rcmd, pl, rc = self._call(
            515,
            self.codec.field(1, 1) + self.codec.field(4, av) + self.codec.field(6, 1),
        )
        self.assertEqual((rcmd, rc), (516, 0))
        self.assertEqual(self.save.reload()["openworld"]["maps"]["1"]["stage_avatars"][0]["hp_percent"], 85)

    def test_quest_lifecycle(self):
        self.assertEqual(self._call(525, self.codec.field(1, 1))[2], 0)
        rcmd, pl, rc = self._call(527, self.codec.field(1, 1))
        self.assertEqual((rcmd, rc), (528, 0))
        quests = self.codec.decode(pl).get(2, [])
        self.assertGreaterEqual(len(quests), 1)
        keys = {r["key_quest_id"] for r in openworld.ow_catalog()["quest_levels"]["1"].values()}
        qid = next(i for q in quests if (i := self.codec.decode(q)[2][0]) not in keys)

        # Choose -> Finish -> Reward
        self.assertEqual(self._call(529, self.codec.field(1, 1) + self.codec.field(2, qid))[2], 0)
        self.assertEqual(self._call(539, self.codec.field(1, 1) + self.codec.field(2, qid) + self.codec.field(3, 30))[2], 0)
        rcmd, pl, rc = self._call(533, self.codec.field(1, 1) + self.codec.field(2, qid))
        self.assertEqual((rcmd, rc), (534, 0))

        # Refresh & Key Quest reward
        self.assertEqual(self._call(531, self.codec.field(1, 1))[2], 0)
        before = deepcopy(self.save.reload())
        self.assertEqual(self._call(614, self.codec.field(1, 1))[2], 1)
        self.assertEqual(self.save.reload(), before)

    def test_peripherals_cook_tech_boss_mecha(self):
        # Cook
        self.save.data["materials"] = [{"id": r["id"], "num": r["num"]}
                                       for r in openworld.ow_catalog()["cooks"]["1010"]["costs"]]
        self.assertEqual(self._call(543, self.codec.field(1, 1010) + self.codec.field(2, 101) + self.codec.field(3, 1))[2], 0)
        self.assertEqual(self.save.reload()["openworld"]["cooks"]["1010"], 1)

        # Tech skill unlock
        self.assertEqual(self._call(1057, self.codec.field(1, 1) + self.codec.field(2, 5))[2], 0)
        self.assertIn(5, self.save.reload()["openworld"]["maps"]["1"]["unlock_skill_list"])

        # Boss hunt: choose -> kill -> reward -> reset
        self.assertEqual(self._call(1712, self.codec.field(1, 1) + self.codec.field(2, 125))[2], 0)
        self.assertEqual(self._call(1714, self.codec.field(1, 1) + self.codec.field(2, 0) + self.codec.field(3, 45))[2], 0)
        self.assertIn(125, self.save.reload()["openworld"]["maps"]["1"]["boss_hunt"]["killed_boss_id_list"])
        self.assertEqual(self._call(1718, self.codec.field(1, 1) + self.codec.field(2, 125))[2], 0)
        self.assertEqual(self._call(1728, self.codec.field(1, 1) + self.codec.field(2, 125))[2], 0)

        # Mecha make + GetEquipmentDataRsp tag 6 sync + Team + Port + Defense
        from unittest.mock import patch
        openworld._ensure_ow(self.save.data)
        self.assertNotEqual(self._call(1643, self.codec.field(1, 1))[2], 0)
        self.save.data['openworld']['maps']['2']['tech_level'] = 3
        self.save.data['materials'].append(dict(id=5400,num=8))
        with patch.object(openworld.random, 'choice', side_effect=lambda pool: next(x for x in pool if x['can_ride'])):
            rcmd, pl, rc = self._call(1643, self.codec.field(1, 1))
        self.assertEqual((rcmd, rc), (1644, 0))
        mechas = self.save.reload()["mechas"]
        self.assertEqual(len(mechas), 1)
        eq_cmd, eq_pl, eq_rc = core_login.equipment_data(
            self.save,
            self.codec.field(1, 0) + self.codec.field(2, 0) + self.codec.field(3, 0),
            self.codec,
        )
        self.assertEqual((eq_cmd, eq_rc), (27, 0))
        self.assertEqual(len(self.codec.decode(eq_pl).get(6, [])), 1)

        mem = self.codec.field(1, 1) + self.codec.field(2, mechas[0]["unique_id"])
        self.assertEqual(self._call(1621, self.codec.field(1, 0) + self.codec.field(2, mem) + self.codec.field(3, 1))[2], 0)
        self.assertEqual(self._call(1623)[2], 0)
        self.assertEqual(self._call(1650, self.codec.field(1, 1) + self.codec.field(2, mechas[0]["id"]))[2], 0)
        self.assertEqual(self._call(1635)[2], 0)
        self.assertEqual(self._call(1625)[2], 0)
        self.assertEqual(self._call(1627, self.codec.field(1, 1) + self.codec.field(2, 1) + self.codec.field(3, 12000))[2], 0)

    def test_gm_cycle_switching_and_unlock_all(self):
        state = self.save.reload()
        st = openworld.gm_apply(state, "ow_set_cycle", {"map_id": 1, "cycle": 3})
        self.assertEqual(st["map1_cycle"], 3)
        self.assertIn(207, state["openworld"]["finish_story_ids"])

        # Adjusting inactive map cycle is rejected until player clears activation and activates map 2 in-game
        with self.assertRaises(ValueError):
            openworld.gm_apply(state, "ow_set_cycle", {"map_id": 2, "cycle": 13})

        st = openworld.gm_apply(state, "ow_open_map_select", True)
        self.assertEqual(st["active_map_id"], 0)
        self.save.commit()
        self.assertEqual(self._call(1059, self.codec.field(1, 2))[2], 0)
        state = self.save.reload()

        st = openworld.gm_apply(state, "ow_set_cycle", {"map_id": 2, "cycle": 13})
        self.assertEqual(st["map2_cycle"], 13)
        self.assertIn(308, state["openworld"]["finish_story_ids"])
        self.assertIn(606, state["openworld"]["finish_story_ids"])
        self.assertGreaterEqual(st["mecha_count"], 1)

        st = openworld.gm_apply(state, "ow_unlock_all", True)
        self.assertEqual(st["map1_cycle"], 4)
        self.assertEqual(st["map2_cycle"], 14)
        self.assertEqual(st["map1_quest_level"], 30)
        self.assertEqual(st["map2_quest_level"], 30)

        st = openworld.gm_apply(state, "ow_reset_quests", True)
        self.assertEqual(st["map1_active_quests"], 0)

        st = openworld.gm_apply(state, "ow_reset_map", 1)
        self.assertEqual(st["map1_cycle"], 1)


if __name__ == "__main__":
    unittest.main()
