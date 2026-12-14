import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from game29 import CODEC
from modules29 import home, home_full, router
from modules29.presets_gm import CATALOG, ROWS
from save29 import Save


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def fields(*values):
    return b"".join(CODEC.field(tag, val) for tag, val in enumerate(values, 1))


def furniture_request(*rows):
    return b"".join(CODEC.field(1, fields(*row)) for row in rows)


class HomeEconomyTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.path = Path(temp) / "save.json"
        self.seed = json.loads((FIXTURES / "save_v29_lv80.json").read_text(encoding="utf8"))
        self.now = self.enterContext(patch.object(home_full.time, "time", return_value=10_000))
        self.catalog = {"records": CATALOG}

    def open(self):
        self.path.write_text(json.dumps(self.seed), encoding="utf8")
        self.save = Save(self.path)

    def request(self, cmd, *values, body=None, rc=0):
        cmd_out, wire, result = router.dispatch(
            cmd, self.save, fields(*values) if body is None else body, CODEC, self.catalog
        )
        self.assertEqual((cmd_out, result), (cmd + 1, rc))
        self.assertEqual(CODEC.decode(wire)[1], [rc])
        return CODEC.decode(wire)

    def assert_rejected(self, cmd, *values, rc=1, body=None):
        before = self.path.read_bytes()
        self.request(cmd, *values, rc=rc, body=body)
        self.assertEqual(self.path.read_bytes(), before)

    def test_cabin_timer_material_spend_and_replay(self):
        self.seed["main"].update(scoin=2_000, hcoin=0)
        self.seed["materials"] = [{"id": 6015, "num": 1}]
        self.open()
        self.assert_rejected(158, 1, rc=4)
        self.assert_rejected(162, 1)
        self.assert_rejected(358, 6015, 1)
        self.save.reload()["materials"].append({"id": 4001, "num": 1})
        self.save.commit()
        self.request(158, 1)
        self.assertEqual(self.save.reload()["main"]["scoin"], 100)
        self.assert_rejected(162, 1, rc=2)
        self.assert_rejected(358, 6015, 4)
        self.request(358, 6015, 1)
        self.save = Save(self.path)
        self.assertEqual(self.save.reload()["island"]["cabin_upgrades"], {"1": 11_200})
        self.assert_rejected(358, 6015, 1, rc=2)
        self.now.return_value = 11_199
        self.assert_rejected(162, 1, rc=2)
        self.now.return_value += 1
        self.request(162, 1)
        self.assert_rejected(162, 1)
        self.assertEqual(self.save.reload()["island"]["cabin_levels"], {"1": 2})

    def test_confirmed_finish_uses_incremental_price_once(self):
        self.assertEqual([home_full.cabin_finish_price(n) for n in (0,1,60,61,2687,3600,3601,86400)], [0,1,1,2,10,13,14,175])
        self.seed['main']['hcoin'] = 10
        self.seed['island'] = {'cabin_upgrades': {'1': 12687}, 'cabin_levels': {'1': 2}}
        self.open()
        self.request(162, 1)
        self.assertEqual(self.save.reload()['main']['hcoin'], 0)
        self.assertEqual(self.save.data['island']['cabin_levels']['1'], 3)
        self.assert_rejected(162, 1)

    def test_collect_level_stock_progress_tech_and_reset_cost(self):
        self.seed["main"]["scoin"] = 5_000
        self.seed["island"] = {"cabin_levels": {"3": 2}, "collect_started_at": 9_995}
        self.open()
        self.assert_rejected(164, 3, 123, 456)
        self.assert_rejected(164, 3, 1, 0, rc=4)
        self.request(164, 3, 0, 0)
        self.request(164, 3, 1, 0)
        self.now.return_value += 60
        self.assertEqual(self.request(183)[2], [5])
        self.assertEqual(self.request(183)[3], [10_085])
        self.assertEqual(self.request(181)[2], [5])
        self.assert_rejected(181)
        self.assertEqual(self.request(183)[3], [10_085])
        self.save = Save(self.path)
        self.now.return_value = 10_085
        self.assertEqual(self.request(183)[2], [2])
        self.request(166, 3)
        self.assertEqual(self.save.reload()["main"]["scoin"], 3_505)
        self.assertEqual(self.request(183)[2], [2])
        self.assert_rejected(166, 3)
        self.now.return_value += 86_400
        self.assertEqual(self.request(183)[2], [1850])

    def test_furniture_costs_place_and_recycle_are_atomic(self):
        self.seed["dormitory"] = {}
        self.seed["materials"] = [{"id": 3108, "num": 400}, {"id": 3122, "num": 209}]
        self.open()
        self.assert_rejected(721, body=furniture_request((140001, 1), (140002, 1)), rc=5)
        self.assert_rejected(721, body=furniture_request((140001, 1), (999999, 1)))
        self.assert_rejected(780, 140401, rc=6)
        self.assert_rejected(721, body=furniture_request((140401, 1)), rc=2)
        self.request(721, body=furniture_request((140001, 1)))
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 3)
        self.request(705, 101, 1011, fields(140001, 1, 2, 0, 0))
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 2)
        self.request(705, 101, 1011, fields(140015, 0, 0, 0, 0))
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 3)
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140015"], 2)
        self.save.reload()["materials"][0]["num"] = ROWS["MaterialData"][3108]["quantityLimit"]
        self.save.commit()
        self.assert_rejected(1629, body=furniture_request((140001, 1)))
        self.save.reload()["materials"][0]["num"] = 0
        self.save.commit()
        response = self.request(1629, body=furniture_request((140001, 1)))
        self.assertEqual(CODEC.decode(response[2][0]), {1: [3108], 2: [100]})
        self.assertEqual(self.save.reload()["dormitory"]["depot"]["140001"], 2)
        self.assertEqual(self.save.reload()["materials"][0]["num"], 100)

    def test_facility_start_early_finish_refund_and_cold_restart(self):
        self.seed["dormitory"]["facility_levels"] = {"7": 2}
        self.seed["avatars"][0]["dorm_skill_point"] = 49
        self.open()
        self.assert_rejected(729, 1, rc=3)
        self.assert_rejected(727, 1, 99999, rc=5)
        start = CODEC.field(1, fields(2, 1, 101))
        self.request(727, body=start)
        self.assertEqual(self.save.reload()["dormitory"]["power"], 40)
        self.assert_rejected(727, body=start, rc=3)
        self.assert_rejected(729, 2, rc=4)
        self.request(731, 2)
        self.assertEqual(self.save.reload()["dormitory"]["power"], 50)
        self.assert_rejected(731, 2, rc=2)
        self.request(727, body=start)
        self.save = Save(self.path)
        self.now.return_value += 36_000
        self.assert_rejected(731, 2, rc=3)
        self.request(729, 2)
        self.assertEqual(self.save.reload()["avatars"][0]["dorm_skill_point"], 50)
        self.assert_rejected(729, 2, rc=3)

    def test_occupancy_tracks_memoir_ownership_and_preserves_legacy_residents(self):
        self.seed["stigmata"] = []
        for avatar in self.seed["avatars"]:
            for slot in (1, 2, 3):
                avatar[f"stigmata_unique_id_{slot}"] = 0
        self.seed["dormitory"]["room_avatars"] = {"1012": [70004]}
        self.open()
        self.assert_rejected(711, 101, fields(1011, 70005), rc=4)
        self.request(711, 101, fields(1011, 101))
        self.assertEqual(self.save.reload()["dormitory"]["room_avatars"], {"1011": [101], "1012": [70004]})
        self.request(711, 101, fields(1012))
        self.assert_rejected(711, 101, fields(1012, 70004), rc=4)
        self.save.reload()["stigmata"].append({"id": 30010, "unique_id": 9500, "level": 1, "exp": 0})
        self.save.commit()
        self.request(711, 101, fields(1012, 70004))
        self.assertEqual(self.save.reload()["dormitory"]["room_avatars"]["1012"], [70004])
