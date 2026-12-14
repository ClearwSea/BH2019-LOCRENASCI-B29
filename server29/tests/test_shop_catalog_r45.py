"""R45 fixture regressions that do not depend on live shop or GM state."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import unittest


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class ShopCatalogR45Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((FIXTURES / "shop_catalog.json").read_text(encoding="utf-8"))
        cls.growth = json.loads((FIXTURES / "growth_catalog.json").read_text(encoding="utf-8"))["records"]
        cls.goods = cls.catalog["goods"]
        cls.shelves = defaultdict(list)
        for row in cls.goods.values():
            cls.shelves[row["shelf"]].append(row)

    def test_disabled_affix_title_offers(self):
        self.assertTrue({8002, 8202, 8301, 8302}.isdisjoint(
            row["item_id"] for row in self.goods.values() if row["kind"] == "material"))
        self.assertTrue({"800707", "800708", "800709", "800754"}.isdisjoint(self.goods))
        self.assertTrue({"210", "308", "309", "310"}.isdisjoint(self.catalog["aliases"]))
        self.assertEqual(self.catalog["meta"]["kept_by_shelf"],
                         dict(Counter(str(row["shelf"]) for row in self.goods.values())))

    def test_new_ids_and_legacy_links(self):
        sequence = [int(gid) for gid in self.goods]
        self.assertEqual(sequence, sorted(set(sequence)))
        self.assertEqual(sequence[0], 800001)
        self.assertEqual([row["id"] for row in self.goods.values()], sequence)
        for legacy_gid, current_gid in self.catalog["aliases"].items():
            self.assertIsInstance(current_gid, int)
            self.assertNotIn(legacy_gid, self.goods)
            self.assertIn(str(current_gid), self.goods)
        self.assertEqual(self.goods[str(self.catalog["aliases"]["70"])]["item_id"], 20016)
        self.assertNotIn("35556", self.catalog["aliases"])
        self.assertFalse(any(row["item_id"] in {7266, 7390} for row in self.goods.values()))

    def test_material_first_page_and_bulk_offers(self):
        expected = [
            *range(1001, 1009), *range(3001, 3009), 2005, 2008,
            *range(4001, 4013), 6001, 6002,
        ]
        self.assertEqual([row["item_id"] for row in self.shelves[1][:32]], expected)
        self.assertTrue(all(row["item_num"] == 1 for row in self.shelves[1][:32]))
        by_spec = {(row["item_id"], row["item_num"]): row for row in self.shelves[1]}
        self.assertEqual(len(by_spec), len(self.shelves[1]))
        for iid in expected[:30]:
            single, bulk = by_spec[iid, 1], by_spec[iid, 10]
            self.assertIn(single["scoin"], {2000, 5000, 15000})
            self.assertEqual(bulk["scoin"], 10 * single["scoin"])
            self.assertEqual((single["max_buy_times"], bulk["max_buy_times"]), (0, 0))
        self.assertEqual(self.shelves[8][0]["item_id"], 1101)
        self.assertTrue(all(row["price_rate_id"] == 10 for row in self.shelves[1] if row["max_buy_times"] == 0))

    def test_materials_for_current_skill_and_equipment_recipes_are_sold(self):
        material_ids = {int(iid) for iid in self.catalog["material_limits"]}
        requirements = set()
        equipment = [*self.growth["WeaponData"], *self.growth["StigmataData"]]
        equipment_ids = {row["ID"] for row in equipment}
        for row in equipment:
            if row["evoID"]:
                for requirement in row["evoMaterial"]:
                    item_id, amount, *_ = map(int, requirement.split(":"))
                    if amount and item_id not in equipment_ids:
                        requirements.add(item_id)
        for table, field in (("AvatarSubSkillData", "unlockItemList"), ("AvatarSubSkillLevelDataV2", "ItemList")):
            for row in self.growth[table]:
                requirements.update(entry["itemMetaID"] for entry in row[field] if entry["itemNum"])
        materials = {row["item_id"] for row in self.shelves[1] if not row["max_buy_times"]}
        self.assertLessEqual(requirements | {3000}, material_ids)
        self.assertLessEqual(requirements | {3000}, materials)

    def test_fragment_ranks_and_posted_bundle_prices(self):
        singles, bundles = self.shelves[2][:39], self.shelves[2][39:]
        ids = [row["item_id"] for row in singles]
        self.assertEqual([row["item_id"] for row in bundles], ids)
        self.assertEqual(len(set(ids)), 39)
        self.assertEqual(self.catalog["fragment_avatars"]["10704"], 704)
        avatar_stars = {row["avatarID"]: row["unlockStar"] for row in self.growth["AvatarData"]}
        fragment_avatars = self.catalog["fragment_avatars"]
        ranks = [avatar_stars[fragment_avatars[str(iid)]] for iid in ids]
        self.assertEqual(ranks, [1] * 4 + [2] * 21 + [3] * 14)
        paired_prices = Counter()
        for single, bundle in zip(singles, bundles, strict=True):
            self.assertEqual((single["item_num"], bundle["item_num"]), (1, 20))
            self.assertEqual((single["max_buy_times"], bundle["max_buy_times"]), (0, 0))
            price_pair = (single["scoin"], single["hcoin"], bundle["scoin"], bundle["hcoin"])
            paired_prices[price_pair] += 1
        self.assertEqual(paired_prices, {
            (15000, 0, 250000, 0): 4,
            (25000, 0, 400000, 0): 21,
            (0, 60, 0, 1200): 14,
        })
        moon = singles[ids.index(10704)]
        self.assertEqual(moon["hcoin"], 60)

    def test_equipment_prices_and_gift_pack_merges(self):
        for shelf, crystals in ((3, 280), (4, 240)):
            equipment = self.shelves[shelf]
            self.assertEqual(len({row["item_id"] for row in equipment}), len(equipment))
            for row in equipment:
                self.assertEqual((row["item_level"], row["item_num"], row["max_buy_times"]), (1, 1, 0))
                self.assertIn((row["scoin"], row["hcoin"]), {(10000, 0), (20000, 0), (50000, 0), (0, crystals)})
        self.assertIn(20333, {row["item_id"] for row in self.shelves[3]})
        self.assertNotIn(20334, {row["item_id"] for row in self.shelves[3]})
        self.assertNotIn(6, self.shelves)
        self.assertEqual(len(self.shelves[9]), 22)
        self.assertTrue(all(row["max_buy_times"] == 0 for row in self.shelves[9]))
        for old, duplicate in (("710043", "710064"), ("710044", "710065")):
            self.assertEqual(self.catalog["aliases"][old], self.catalog["aliases"][duplicate])


if __name__ == "__main__":
    unittest.main()
