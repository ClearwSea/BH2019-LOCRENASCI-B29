"""Unit tests for R11 GalTouch/GalInteract, Guide 90836, and Full Home/Dorm/Island/GrandKey endpoints."""

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

import game29
from modules29 import core_login, home_full, init_compat, router
from save29 import Save

CODEC = game29.CODEC
FIXTURES = SERVER_DIR / "fixtures"


class R11ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        save_path = Path(self.tmp.name) / "save.json"
        base = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf-8"))
        base.setdefault("local_config", {
            "values": {
                "stamina_recover_config_time": 360,
                "skill_point_recover_config_time": 360,
                "avatar_revive_hcoin_cost": 10,
                "same_type_power_up_rate": 120,
                "day_time_offset": 14400,
                "power_up_scoin_cost_rate": 100,
                "max_friend_num": 50,
                "endless_min_player_level": 25,
            }
        })
        save_path.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
        self.save = Save(save_path)
        self.catalog = json.loads((FIXTURES / "p1_catalog.json").read_text(encoding="utf-8"))
        self.catalog["growth"] = json.loads((FIXTURES / "growth_catalog.json").read_text(encoding="utf-8"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_native_head_points_are_applied_once_and_explicit_cap_is_preserved(self):
        state = self.save.reload()
        state["local_config"]["values"]["avatar_max_add_goodfeel"] = 54321
        avatar = next(a for a in state["avatars"] if a["id"] == 101)
        avatar.update(touch_goodfeel=0, today_has_add_goodfeel=0, stage_goodfeel=7)
        self.save.commit()
        _, payload, _ = init_compat.config(self.save, CODEC, lambda _: None, self.catalog)
        self.assertEqual(CODEC.decode(payload)[12], [54321])
        total = 0
        for amount in (300, 500, 1000, 3000, 0):
            cmd, _, rc = router.dispatch(
                154, self.save, CODEC.field(1, 101) + CODEC.field(2, amount), CODEC, self.catalog
            )
            self.assertEqual((cmd, rc), (155, 0))
            total += amount
            avatar = next(a for a in self.save.reload()["avatars"] if a["id"] == 101)
            self.assertEqual(avatar["touch_goodfeel"], total)
            self.assertEqual(avatar["today_has_add_goodfeel"], total)
            self.assertEqual(avatar["stage_goodfeel"], 7)

    def test_galtouch_and_galinteract_wire(self):
        # GetConfigRsp must expose avatar_max_add_goodfeel (12) and is_can_gal_touch (87)
        cmd, payload, rc = init_compat.config(self.save, CODEC, lambda _: None, self.catalog)
        self.assertEqual((cmd, rc), (111, 0))
        cfg = CODEC.decode(payload)
        self.assertEqual(cfg[12], [99_999_999])
        self.assertEqual(cfg[87], [1])

        # AddGoodfeel (154 -> 155)
        cmd, payload, rc = router.dispatch(
            154, self.save, CODEC.field(1, 101) + CODEC.field(2, 25), CODEC, self.catalog
        )
        self.assertEqual((cmd, rc), (155, 0))
        av = next(a for a in self.save.reload()["avatars"] if a["id"] == 101)
        self.assertEqual(av["touch_goodfeel"], 25)
        self.assertEqual(av["today_has_add_goodfeel"], 25)

        # Avatar wire includes tag 12 (today_has_add_goodfeel)
        cmd, av_wire, rc = core_login.avatar_data(self.save, CODEC.field(1, 101), CODEC)
        self.assertEqual((cmd, rc), (25, 0))
        av_fields = CODEC.decode(CODEC.decode(av_wire)[2][0])
        self.assertEqual(av_fields[11], [25])
        self.assertEqual(av_fields[12], [25])

        # GetGalInteractTriggerEvent (913 -> 914)
        cmd, payload, rc = router.dispatch(
            913, self.save, CODEC.field(1, 101) + CODEC.field(2, 1010101), CODEC, self.catalog
        )
        self.assertEqual((cmd, rc), (914, 0))
        rsp = CODEC.decode(payload)
        self.assertEqual(rsp[2], [1010101])
        self.assertEqual(rsp[3], [101])

        # TakeGalInteractTriggerEvent (915 -> 916)
        cmd, payload, rc = router.dispatch(
            915, self.save, CODEC.field(1, 101) + CODEC.field(2, 1010101), CODEC, self.catalog
        )
        self.assertEqual((cmd, rc), (916, 0))
        av = next(a for a in self.save.reload()["avatars"] if a["id"] == 101)
        self.assertEqual(av["touch_goodfeel"], 25 + 100)  # R14 first TouchLevelData tier

    def test_guide_90836_accepted(self):
        cmd, payload, rc = init_compat.finish_guide(
            self.save, {1: [90836]}, CODEC, lambda _: None
        )
        self.assertEqual((cmd, rc), (130, 0))
        self.assertIn(90836, self.save.reload()["finished_guides"])

    def test_dormitory_full_endpoints(self):
        state = self.save.reload()
        state["materials"] = [{"id": i, "num": n} for i, n in ((3108, 800), (3122, 210), (3131, 1), (3110, 14))]
        dorm = state["dormitory"]
        dorm["has_unlock_furniture_id_list"].remove(140401)
        dorm["room_furniture"] = {"1012": [[fid, 0, 0, 0, 0] for fid in (140402, 140401, 140404)]}
        dorm["facility_levels"] = {"7": 3}
        self.save.commit()
        # A paid purchase and paid blueprint precede moving one copy into the room.
        self.assertEqual(router.dispatch(721, self.save, CODEC.field(1, 50001) + CODEC.field(2, 2), CODEC, self.catalog)[2], 1)
        self.assertEqual(router.dispatch(721, self.save, CODEC.field(1, 140001) + CODEC.field(2, 2), CODEC, self.catalog)[2], 0)
        self.assertEqual(router.dispatch(780, self.save, CODEC.field(1, 140401), CODEC, self.catalog)[2], 0)
        furn = b"".join(CODEC.field(t, v) for t, v in enumerate((140001, 1, 2, 0, 0), 1))
        self.assertEqual(
            router.dispatch(705, self.save, CODEC.field(1, 101) + CODEC.field(2, 1011) + CODEC.field(3, furn), CODEC, self.catalog)[2],
            0,
        )
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 3)

        # Unlock house (709) & level up dorm (713) & SNS (735)
        self.assertEqual(router.dispatch(709, self.save, CODEC.field(1, 102), CODEC, self.catalog)[2], 0)
        self.assertEqual(router.dispatch(713, self.save, CODEC.field(1, 101), CODEC, self.catalog)[2], 0)
        self.assertEqual(router.dispatch(735, self.save, CODEC.field(1, 101) + CODEC.field(2, 1011) + CODEC.field(4, 1), CODEC, self.catalog)[2], 0)

        # Dormitory entry RPCs: GetDormData(data_type=3), GetDormSnsData(737), CheckDormLikesDrop(1111), etc.
        cmd, payload, rc = router.dispatch(701, self.save, CODEC.field(1, 3), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (702, 0))
        self.assertEqual(router.dispatch(737, self.save, b"", CODEC, self.catalog)[0:3:2], (738, 0))
        self.assertEqual(router.dispatch(1111, self.save, b"", CODEC, self.catalog)[0:3:2], (1112, 0))
        self.assertEqual(router.dispatch(1109, self.save, b"", CODEC, self.catalog)[0:3:2], (1110, 3))
        self.assertEqual(router.dispatch(715, self.save, CODEC.field(1, 101) + CODEC.field(2, 0) + CODEC.field(3, "宿舍".encode()), CODEC, self.catalog)[0:3:2], (716, 0))
        self.assertEqual(router.dispatch(717, self.save, CODEC.field(1, 1) + CODEC.field(2, 101), CODEC, self.catalog)[0:3:2], (718, 2))
        self.assertEqual(router.dispatch(741, self.save, CODEC.field(1, 1001), CODEC, self.catalog)[0:3:2], (742, 2))
        self.assertEqual(router.dispatch(1631, self.save, b"", CODEC, self.catalog)[0:3:2], (1632, 0))
        self.assertEqual(router.dispatch(1633, self.save, b"", CODEC, self.catalog)[0:3:2], (1634, 0))

        # Upgrades and training survive their separate timed transitions.
        with patch.object(home_full.time, "time", return_value=10_000) as clock:
            self.assertEqual(router.dispatch(723, self.save, CODEC.field(1, 1) + CODEC.field(2, 2), CODEC, self.catalog)[2], 0)
            self.assertEqual(router.dispatch(725, self.save, b"", CODEC, self.catalog)[2], 3)
            clock.return_value = 13_600
            self.assertEqual(router.dispatch(725, self.save, b"", CODEC, self.catalog)[2], 0)
            start = CODEC.field(1, 1) + CODEC.field(2, 101)
            self.assertEqual(router.dispatch(727, self.save, start, CODEC, self.catalog)[2], 0)
            self.assertEqual(router.dispatch(729, self.save, CODEC.field(1, 1), CODEC, self.catalog)[2], 4)
            self.assertEqual(router.dispatch(731, self.save, CODEC.field(1, 1), CODEC, self.catalog)[2], 0)
            self.assertEqual(router.dispatch(727, self.save, start, CODEC, self.catalog)[2], 0)
            clock.return_value += 50_400
            self.assertEqual(router.dispatch(729, self.save, CODEC.field(1, 1), CODEC, self.catalog)[2], 0)

    def test_island_venture_grandkey_sweep_endpoints(self):
        # Cabins require a current upgrade, adjacent technology and actual materials.
        def request(command, *values):
            body = b"".join(CODEC.field(tag, value) for tag, value in enumerate(values, 1))
            return router.dispatch(command, self.save, body, CODEC, self.catalog)[2]

        state = self.save.reload()
        state["island"] = {"cabin_levels": {"1": 8}}
        state["materials"] = [{"id": i, "num": n} for i, n in ((5022, 3), (4002, 3), (4006, 3), (4010, 3), (4001, 1), (4005, 1), (4009, 1), (6015, 1))]
        self.save.commit()
        self.assertEqual(request(160, 1), 0)
        self.assertEqual(request(162, 1), 1)
        self.assertEqual(request(164, 1, 1, 2), 1)
        self.assertEqual(request(164, 3, 0, 0), 0)
        self.assertEqual(request(166, 3), 0)
        with patch.object(home_full.time, "time", return_value=10_000) as clock:
            self.assertEqual(request(158, 4), 0)
            self.assertEqual(request(358, 6015, 1), 0)
            clock.return_value = self.save.reload()["island"]["cabin_upgrades"]["4"]
            self.assertEqual(request(162, 4), 0)

        # Ventures: get (168), refresh (171), info (221), dispatch (173), speedup (209), reward (175), cancel (177)
        cmd, payload, rc = router.dispatch(168, self.save, b"", CODEC, self.catalog)
        self.assertEqual((cmd, rc), (169, 0))
        self.assertEqual(len(CODEC.decode(payload)[2]), 4)
        self.assertEqual(router.dispatch(171, self.save, b"", CODEC, self.catalog)[2], 0)
        self.assertEqual(router.dispatch(221, self.save, b"", CODEC, self.catalog)[2], 0)
        _, current, rc = router.dispatch(168, self.save, b"", CODEC, self.catalog)
        self.assertEqual(rc, 0)
        vid = CODEC.decode(CODEC.decode(current)[2][0])[1][0]
        state = self.save.reload()
        state["main"].update(level=25, stamina=100)
        state["island"]["ventures"] = [{"id": 1}]
        state["materials"].append({"id": 6011, "num": 1})
        next(a for a in state["avatars"] if a["id"] == 101)["level"] = 10
        self.save.commit()
        vid = 1
        self.assertEqual(request(173, vid, 101), 0)
        self.assertEqual(request(209, 0, 0, vid), 1)
        self.assertEqual(request(209, 6011, 1, vid), 0)
        self.assertEqual(router.dispatch(175, self.save, CODEC.field(1, vid), CODEC, self.catalog)[2], 0)
        snapshot = self.save.reload()
        self.assertEqual(snapshot['daily_runtime']['progress']['37018'],1)
        self.assertNotEqual(router.dispatch(175, self.save, CODEC.field(1, vid), CODEC, self.catalog)[2], 0)
        self.assertEqual(self.save.reload()['daily_runtime'],snapshot['daily_runtime'])
        self.assertNotEqual(router.dispatch(177, self.save, CODEC.field(1, vid), CODEC, self.catalog)[2], 0)

        # GrandKey: get (606 -> 201..204), levelup (853), breach (857), activate (859), reset (855), contrast (861)
        state = self.save.reload()
        for uid, wid in enumerate((20590, 20640, 21001), 99010):
            state["weapons"].append(dict(unique_id=uid, id=wid, level=30, exp=0, is_protected=False))
        state["materials"] = [dict(id=i, num=n) for i, n in ((5560, 50), (5561, 20), (7244, 50))]
        self.save.commit()
        cmd, payload, rc = router.dispatch(606, self.save, b"", CODEC, self.catalog)
        self.assertEqual((cmd, rc), (607, 0))
        key_ids = [CODEC.decode(raw)[1][0] for raw in CODEC.decode(payload)[2]]
        self.assertEqual(key_ids, [201, 202, 203, 204])
        cmd, payload, rc = router.dispatch(853, self.save, CODEC.field(1, 201), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (854, 0))
        self.assertEqual(CODEC.decode(payload)[3], [2])
        self.assertEqual(router.dispatch(853, self.save, CODEC.field(1, 201), CODEC, self.catalog)[2], 0)
        cmd, payload, rc = router.dispatch(857, self.save, CODEC.field(1, 202), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (858, 0))
        self.assertEqual(CODEC.decode(payload)[3], [1])
        sk = CODEC.field(1, 201) + CODEC.field(2, 20103)
        cmd, payload, rc = router.dispatch(859, self.save, CODEC.field(1, sk), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (860, 0))
        cmd, payload, rc = router.dispatch(855, self.save, CODEC.field(1, 201), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (856, 0))
        self.assertEqual(CODEC.decode(payload)[2], [201])
        cmd, payload, rc = router.dispatch(861, self.save, CODEC.field(1, 10), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (862, 1))

        # A fragment group is not a sweep row. Missing jobs cannot pay.
        self.assertEqual(router.dispatch(1205,self.save,CODEC.field(1,10101)+CODEC.field(2,101),CODEC,self.catalog)[2],1)
        self.assertEqual(router.dispatch(1207,self.save,b"",CODEC,self.catalog)[2],0)
        self.assertEqual(router.dispatch(1209,self.save,CODEC.field(1,10101),CODEC,self.catalog)[2],1)

    def test_r12_bridge_grandkey_and_dorm_regression(self):
        # 1. P0-B: Bridge read-only compat CmdIds return immediate responses
        for req_cmd, (exp_rsp, exp_rc, _) in init_compat.BRIDGE_COMPAT_RESPONSES.items():
            rsp_cmd, payload, rc = init_compat.dispatch(req_cmd, self.save, b"", CODEC, lambda _: None, self.catalog)
            self.assertEqual((rsp_cmd, rc), (exp_rsp, exp_rc))
            self.assertEqual(CODEC.decode(payload)[1], [exp_rc])

        # Only the tuned 29001 counts towards key 203. Verify 859 server-side end_time.
        state = self.save.reload()
        state.setdefault("weapons", []).append({"unique_id": 99001, "id": 20329, "level": 35, "exp": 0, "is_protected": False})
        state["materials"] = [dict(id=i, num=1000) for i in (5560, 5561, 7244)]
        from modules29.presets_gm import replace_state
        replace_state(self.save, state)
        cmd, payload, rc = router.dispatch(606, self.save, b"", CODEC, self.catalog)
        self.assertEqual((cmd, rc), (607, 0))
        keys = {CODEC.decode(raw)[1][0]: CODEC.decode(raw) for raw in CODEC.decode(payload)[2]}
        self.assertEqual(keys[203][3][0], 1)
        self.assertEqual(router.dispatch(861, self.save, CODEC.field(1, 99001), CODEC, self.catalog)[2], 0)
        cmd, payload, rc = router.dispatch(606, self.save, b"", CODEC, self.catalog)
        keys = {CODEC.decode(raw)[1][0]: CODEC.decode(raw) for raw in CODEC.decode(payload)[2]}
        self.assertGreaterEqual(keys[203][3][0], 3)
        for _ in range(2):
            self.assertEqual(router.dispatch(853, self.save, CODEC.field(1, 203), CODEC, self.catalog)[2], 0)
        # 859 with raw_time=3 (hours) -> end_time = now + 10800s
        sk = CODEC.field(1, 203) + CODEC.field(2, 20303) + CODEC.field(3, 3)
        self.assertEqual(router.dispatch(859, self.save, CODEC.field(1, sk), CODEC, self.catalog)[2], 0)
        k203 = next(k for k in self.save.reload()["grand_keys"] if k["id"] == 203)
        self.assertGreater(k203["end_time"], 1_000_000_000)
        # A second tuning of the same UID must fail.
        self.assertEqual(router.dispatch(861, self.save, CODEC.field(1, 99001), CODEC, self.catalog)[2], 1)
        w = next(w for w in self.save.reload()["weapons"] if w["unique_id"] == 99001)
        self.assertEqual(w["id"], 29001)

        # 3. P1-B: Paid furniture, real house level and timed training all persist.
        state = self.save.reload()
        state["materials"].extend([{"id": 3108, "num": 800}, {"id": 3110, "num": 7}])
        state["dormitory"]["room_furniture"] = {
            "1012": [[fid, 0, 0, 0, 0] for fid in (140402, 140401, 140404)]
        }
        self.save.commit()
        sub = CODEC.field(1, 140001) + CODEC.field(2, 2)
        self.assertEqual(router.dispatch(721, self.save, CODEC.field(1, sub), CODEC, self.catalog)[2], 0)
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 4)
        cmd, payload, rc = router.dispatch(713, self.save, CODEC.field(1, 101) + CODEC.field(2, 2), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (714, 0))
        self.assertEqual(CODEC.decode(payload)[2], [101])
        cmd, payload, rc = router.dispatch(701, self.save, CODEC.field(1, 0), CODEC, self.catalog)
        self.assertEqual((cmd, rc), (702, 0))
        house101 = CODEC.decode(CODEC.decode(payload)[3][0])
        self.assertEqual(house101[4], [2])
        with patch.object(home_full.time, "time", return_value=10_000) as clock:
            self.assertEqual(router.dispatch(727, self.save, CODEC.field(1, 1) + CODEC.field(2, 101), CODEC, self.catalog)[2], 0)
            self.assertEqual(router.dispatch(729, self.save, CODEC.field(1, 1), CODEC, self.catalog)[2], 4)
            clock.return_value += 36_000
            self.assertEqual(router.dispatch(729, self.save, CODEC.field(1, 1), CODEC, self.catalog)[2], 0)
        avatar = next(a for a in self.save.reload()["avatars"] if a["id"] == 101)
        self.assertGreater(avatar["level"], 1)


if __name__ == "__main__":
    unittest.main()
