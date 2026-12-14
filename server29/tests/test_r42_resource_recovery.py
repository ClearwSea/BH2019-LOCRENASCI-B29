import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import game29
from modules29 import core_login, init_compat, resource_recovery, router
from modules29.editor_api29 import EditorAPI
from save29 import Save


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CODEC = game29.CODEC


class ResourceRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.path = Path(temp) / "save.json"
        self.clock = self.enterContext(patch.object(resource_recovery, "clock", return_value=1000))

    def open_save(self, **main):
        data = json.loads((FIXTURES / "save_v29.json").read_text(encoding="utf8"))
        data["main"].update(main)
        self.path.write_text(json.dumps(data), encoding="utf8")
        return Save(self.path)

    def request(self, save, command, *args, catalog=None):
        request = b"".join(CODEC.field(tag, value) for tag, value in enumerate(args, 1))
        response, payload, code = router.dispatch(command, save, request, CODEC, catalog)
        return response, CODEC.decode(payload), code

    def project(self, save):
        cmd, body, code = core_login.main_data(save, b"", CODEC)
        self.assertEqual((cmd, code), (11, 0))
        return {tag: values[0] for tag, values in CODEC.decode(body).items()}

    def test_legacy_clock_migration_fractional_progress_and_cold_restart(self):
        save = self.open_save(level=1, stamina=76, skill_point=45)
        reply = self.project(save)
        self.assertEqual([reply[tag] for tag in range(7, 14)], [76, 360, 360, 45, 360, 360, 50])
        before = self.path.read_bytes()
        self.clock.return_value = 1200
        self.assertEqual(self.project(save)[8], 160)
        self.assertEqual(self.path.read_bytes(), before)
        self.clock.return_value = 1800
        reply = self.project(Save(self.path))
        self.assertEqual([reply[tag] for tag in (7, 8, 10, 11)], [78, 280, 47, 280])
        self.clock.return_value = 7200
        reply = self.project(Save(self.path))
        self.assertEqual([reply[tag] for tag in (7, 8, 10, 11)], [80, 0, 50, 0])
        self.assertNotIn("resource_recovery", Save(self.path).reload())

    def test_stamina_caps_and_independent_intervals(self):
        self.assertEqual([resource_recovery.stamina_limit(level) for level in range(1, 11)],
                         [80, 81, 82, 83, 84, 85, 86, 87, 88, 90])
        self.assertEqual(resource_recovery.stamina_limit(80), 160)
        save = self.open_save(level=9, stamina=87, skill_point=0, skill_point_recover_config_time=60)
        self.clock.return_value = 1360
        reply = self.project(save)
        self.assertEqual([reply[tag] for tag in (7, 8, 10, 11, 12)], [88, 0, 6, 60, 60])
        catalog = json.loads((FIXTURES / "p1_catalog.json").read_text(encoding="utf8"))
        cmd, body, code = init_compat.config(save, CODEC, self.fail, catalog)
        self.assertEqual((cmd, code), (111, 0))
        config = CODEC.decode(body)
        self.assertEqual([config[2][0], config[3][0]], [360, 60])
        save.reload()["main"]["stamina"] = 97
        save.commit()
        self.clock.return_value = 100000
        self.assertEqual([self.project(save)[tag] for tag in (7, 8)], [97, 0])

    def test_purchase_uses_strict_pre_balance_and_preserves_overflow(self):
        save = self.open_save(stamina=81, skill_point=199, skill_point_limit=200, hcoin=50)
        self.assertEqual(self.request(save, 52), (53, {1: [0], 2: [9999], 3: [9999], 4: [10], 5: [50]}, 0))
        self.assertEqual(self.request(save, 54), (55, {1: [0], 2: [10], 3: [50]}, 0))
        self.clock.return_value = 8000
        reply = self.project(Save(self.path))
        self.assertEqual([reply[tag] for tag in (5, 10, 11, 13)], [40, 249, 0, 200])
        for balance in (249, 200):
            save.reload()["main"]["skill_point"] = balance
            save.commit()
            before = self.path.read_bytes()
            self.assertEqual(self.request(save, 54), (55, {1: [4]}, 4))
            self.assertEqual(self.path.read_bytes(), before)
        save.reload()["main"]["skill_point"] = 199
        save.commit()
        self.assertEqual(self.request(save, 54)[2], 0)
        self.assertEqual(save.reload()["main"]["hcoin"], 30)

    def test_skill_spend_starts_clock_and_recovery_is_available_before_purchase(self):
        growth = json.loads((FIXTURES / "growth_catalog.json").read_text(encoding="utf8"))
        save = self.open_save(level=80, stamina=160, skill_point=50, hcoin=30, scoin=1000)
        save.reload()["avatars"][0]["level"] = 7
        save.commit()
        self.clock.return_value = 3700
        self.assertEqual(self.request(save, 50, 101, 11, 101, catalog={"growth": growth})[2], 0)
        reply = self.project(save)
        self.assertEqual([reply[tag] for tag in (6, 10, 11)], [530, 47, 360])
        self.clock.return_value = 4779
        reply = self.project(save)
        self.assertEqual([reply[tag] for tag in (10, 11)], [49, 1])
        self.clock.return_value = 4780
        self.assertEqual(self.request(save, 54), (55, {1: [4]}, 4))
        self.assertEqual(save.reload()["main"]["skill_point"], 50)
        self.assertEqual(save.reload()["main"]["hcoin"], 30)

    def test_cabin_nodes_raise_custom_base_and_reset_without_clipping(self):
        save = self.open_save(skill_point=200, skill_point_limit=200, hcoin=50, scoin=100_000)
        before = self.path.read_bytes()
        self.assertEqual(self.request(save, 164, 4, 0, 1)[2], 5)
        self.assertEqual(self.path.read_bytes(), before)
        state = save.reload()
        state["island"] = {"cabin_levels": {"1": 45, "4": 30}}
        save.commit()
        self.assertEqual(self.request(save, 164, 4, 0, 0)[2], 0)
        self.assertEqual(self.request(save, 164, 4, 0, 1)[2], 0)
        self.assertEqual(self.project(save)[13], 201)
        self.assertEqual(self.request(save, 164, 4, 6, -1)[2], 4)
        # Positions 4102 through 4114 connect this signed node to the existing tree.
        state = save.reload()
        entries = state["island"]["cabin_techs"]["4"]
        entries.extend({"pos_x": x, "pos_y": y}
                       for (x, y), row in resource_recovery.CABIN_SKILL_POINT_NODES.items()
                       if 4102 <= row["ID"] <= 4114)
        save.commit()
        before_signed = self.project(save)[13]
        self.assertEqual(self.request(save, 164, 4, 6, -1)[2], 0)
        before = self.path.read_bytes()
        self.assertEqual(self.request(save, 164, 4, 6, -1)[2], 0)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.project(Save(self.path))[13], before_signed + 3)
        self.assertEqual(save.reload()["main"]["skill_point_limit"], 200)
        self.assertEqual(self.request(save, 54)[2], 0)
        coins = save.reload()["main"]["scoin"]
        self.assertEqual(self.request(save, 166, 4)[2], 0)
        self.assertLess(save.reload()["main"]["scoin"], coins)
        reply = self.project(Save(self.path))
        self.assertEqual([reply[tag] for tag in (10, 11, 13)], [250, 0, 200])

    def test_legacy_signed_node_coordinates_do_not_stack(self):
        save = self.open_save(skill_point=0)
        state = save.reload()
        state["island"] = {
            "cabin_levels": {"4": 48},
            "cabin_techs": {"4": [
                {"pos_x": x, "pos_y": y} for x, y in resource_recovery.CABIN_SKILL_POINT_NODES
            ] + [
                {"pos_x": 6, "pos_y": 0xffffffffffffffff},
                {"pos_x": 99, "pos_y": 99},
            ]},
        }
        save.commit()
        self.assertEqual(self.project(Save(self.path))[13], 110)

    def test_editor_keeps_the_committed_revision_after_clock_changes(self):
        save = self.open_save(level=1, stamina=80, skill_point=50)
        def fixture(name):
            return json.loads((FIXTURES / name).read_text(encoding="utf8"))
        catalog = {
            "records": fixture("p1_catalog.json")["records"],
            "growth": fixture("growth_catalog.json"),
            "editor29": fixture("editor_catalog29.json"),
        }
        editor = EditorAPI(save, catalog, {}, {})
        for kind in ("starter", "starter_first_login"):
            template = editor.dispatch("create", {"uid": 1, "kind": kind})["account"]
            self.assertEqual(template["main"]["stamina"], 80)
        account = editor.dispatch("load", {"id": "current"})["account"]
        self.assertNotIn("resource_recovery", account)
        account["main"]["stamina"] = 79
        account = editor.dispatch("save", {"account": account})["account"]
        self.assertEqual(account["resource_recovery"], {"stamina": 1360})
        account["main"]["stamina"] = 80
        account = editor.dispatch("save", {"account": account})["account"]
        self.assertNotIn("resource_recovery", account)


if __name__ == "__main__":
    unittest.main()
