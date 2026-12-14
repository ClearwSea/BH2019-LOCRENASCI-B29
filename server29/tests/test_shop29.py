"""Unit tests for JP 2.9 cleaned 9-shelf Shop & Shopping Mall (Plan A)."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import game29
from modules29 import router, shop29
from save29 import Save


def _make_save(tmpdir: Path) -> Save:
    path = tmpdir / "save.json"
    save = Save(path)
    state = save.reload()
    state["main"].update(
        level=80,
        hcoin=500000,
        scoin=5000000,
        mcoin=50000,
        equipment_size_limit=200,
    )
    # Give ample cost items for testing
    state["materials"] = [
        {"id": 4, "num": 50000},
        {"id": 5, "num": 50000},
        {"id": 1101, "num": 50},
        {"id": 3122, "num": 5000},
        {"id": 7002, "num": 5000},
        {"id": 7156, "num": 500},
        {"id": 7175, "num": 500},
        {"id": 8001, "num": 5000},
        {"id": 8004, "num": 5000},
        {"id": 9004, "num": 5000},
        {"id": 9101, "num": 5000},
    ]
    save.data = state
    save.commit()
    return save


class Shop29Tests(unittest.TestCase):
    def test_depleted_material_is_explicit_on_wire(self):
        from modules29 import core_login
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            save.data["materials"] = [{"id": 4005, "num": 0}]
            save.commit()
            _, payload, _ = core_login.equipment_data(save, game29.field(3, 0), game29.CODEC)
            self.assertEqual(game29.decode(game29.decode(payload)[4][0]), {1:[4005], 2:[0]})

    def test_catalog_coverage_and_legacy_receipt(self):
        for sid in shop29.SHELVES:
            pages = shop29._pages({}, sid)
            all_ids = [gid for page in pages for gid in page]
            self.assertEqual(len(set(all_ids)), len(all_ids))
            if sid != 6:
                self.assertCountEqual(all_ids, shop29._shelf_candidates(sid))
        old, current = next((old, gid) for old, gid in shop29.CATALOG["aliases"].items()
                            if shop29.GOODS[gid]["kind"] == "dress")
        state = {"shop_runtime": {"permanent_records": {old: 1}}}
        for _ in range(2):
            shop29._ensure_runtime(state)
            self.assertEqual(shop29._buy_count(state, 5, current), 1)

    def test_catalog_cleaning_invariants(self):
        meta = shop29.CATALOG["meta"]
        self.assertEqual(len(shop29.GOODS), len(shop29.CATALOG["goods"]))
        self.assertTrue(shop29.CATALOG["aliases"])
        self.assertTrue(all(k in shop29.GOODS for k in shop29.CATALOG["aliases"].values()))
        # Ensure zero dual H+S and zero exotic material-currency costs remain (R28d direct currency)
        for g in shop29.GOODS.values():
            self.assertFalse(g["hcoin"] > 0 and g["scoin"] > 0, f"dual H+S leaked: {g['id']}")
            self.assertEqual(g["cost_items"], [], f"exotic cost_items leaked: {g['id']}")
            self.assertTrue(
                g["scoin"] > 0 or g["hcoin"] > 0 or g["mcoin"] > 0,
                f"zero currency cost: {g['id']}",
            )
        # Ensure all 9 shelves have candidates (22 distinct 2.9 gift packs on shelf 9)
        for sid in range(1, 10):
            self.assertGreater(len(shop29._visible_goods_for_shelf({},sid)), 0, f"empty shelf {sid}")
        self.assertEqual(len(shop29._shelf_candidates(9)), 22)

    def test_shop_list_and_mall_list(self):
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            cmd, payload, rc = router.dispatch(201, save, b"", game29.CODEC, {})
            self.assertEqual((cmd, rc), (202, 0))
            rsp = game29.decode(payload)
            shelves = [game29.decode(b) for b in rsp[2]]
            self.assertEqual([s[1][0] for s in shelves], list(range(1, 9)))
            self.assertEqual(shelves[0][3], [b"BH2019_Shop_1"])
            self.assertEqual([s[23][0] for s in shelves], list(range(1, 9)))

            # Shopping Mall (1652 -> 1653) returns Gift Pack (9) exclusively
            cmd, payload, rc = router.dispatch(1652, save, b"", game29.CODEC, {})
            self.assertEqual((cmd, rc), (1653, 0))
            mall = [game29.decode(b) for b in game29.decode(payload)[2]]
            self.assertEqual([s[1][0] for s in mall], [9])
            self.assertEqual(mall[0][3], [b"BH2019_Shop_9"])

    def test_buy_material_discount_and_price_rate(self):
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            gid = shop29._visible_goods_for_shelf(save.reload(), 1)[0]
            row = shop29.GOODS[gid]
            self.assertEqual(row["item_id"],1001)
            before = save.reload()["main"]["scoin"]
            for _ in range(2):
                self.assertEqual(router.dispatch(203,save,game29.field(1,1)+game29.field(2,gid),game29.CODEC,{})[2],0)
            self.assertEqual(save.reload()["main"]["scoin"],before - 4000)
            for rid, cost, expected in [(1,10,[10,20,30]),(2,380,[380,427]),(10,1400,[1120,1120])]:
                sample = dict(price_rate_id=rid, hcoin=cost, discount=8000 if rid==10 else 10000)
                self.assertEqual([shop29.effective_price(sample,i)["hcoin"] for i in range(len(expected))],expected)

    def test_buy_fragment_weapon_dress_furniture_medal_giftpack(self):
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            state = save.reload()

            # 1) Fragment on shelf 2 (find one purchasable with current inventory)
            vis2 = shop29._visible_goods_for_shelf(state, 2)
            frag_gid = next(g for g in vis2 if not shop29.GOODS[g]["cost_items"] or all(cid in {4,5,1101,3122,7002,7156,7175,8001,8004,9004,9101} for cid,_ in shop29.GOODS[g]["cost_items"]))
            frag_item = shop29.GOODS[frag_gid]["item_id"]
            target_aid = shop29.FRAGMENT_AVATARS[frag_item]
            cmd, _, rc = router.dispatch(203, save, game29.field(1, 2) + game29.field(2, frag_gid), game29.CODEC, {})
            self.assertEqual((cmd, rc), (204, 0))
            av = next(a for a in save.reload()["avatars"] if a["id"] == target_aid)
            self.assertGreaterEqual(av["fragment"], shop29.GOODS[frag_gid]["item_num"])

            # 2) Dress on shelf 5 + permanent sold-out check
            vis5 = shop29._visible_goods_for_shelf(save.reload(), 5)
            dress_gid = next(g for g in vis5 if not shop29._is_dress_owned(save.reload(), shop29.GOODS[g]["item_id"]))
            dress_id = shop29.GOODS[dress_gid]["item_id"]
            cmd, _, rc = router.dispatch(203, save, game29.field(1, 5) + game29.field(2, dress_gid), game29.CODEC, {})
            self.assertEqual((cmd, rc), (204, 0))
            self.assertTrue(shop29._is_dress_owned(save.reload(), dress_id))
            # Re-buying must return RET_BUY_TIMES_LACK (3)
            _, _, rc2 = router.dispatch(203, save, game29.field(1, 5) + game29.field(2, dress_gid), game29.CODEC, {})
            self.assertEqual(rc2, shop29.RET_BUY_TIMES_LACK)

            # 3) GiftPack (MCoin) on shelf 9 -> immediate reward unpack (shop29.CATALOG["aliases"]["710042"] -> 300045 grants +80 hcoin, +100000 scoin)
            vis9 = shop29._visible_goods_for_shelf(save.reload(), 9)
            gp_gid = shop29.CATALOG["aliases"]["710042"]
            self.assertIn(gp_gid, vis9)
            before = save.reload()["main"]
            cmd, _, rc = router.dispatch(203, save, game29.field(1, 9) + game29.field(2, gp_gid), game29.CODEC, {})
            self.assertEqual((cmd, rc), (204, 0))
            after = save.reload()["main"]
            self.assertEqual(after["mcoin"], before["mcoin"] - shop29.effective_price(shop29.GOODS[gp_gid], 0)["mcoin"])
            self.assertEqual(after["hcoin"], before["hcoin"] + 80)
            self.assertEqual(after["scoin"], before["scoin"] + 100000)

            # 4) Furniture & Medal direct grant verification via shelf 7 offset
            furn_gid = next(g for g, r in shop29.GOODS.items() if r["kind"] == "furniture")
            medal_gid = next(g for g, r in shop29.GOODS.items() if r["kind"] == "medal")
            cands7 = shop29._shelf_candidates(7)
            st = save.reload()
            st.setdefault("shop_runtime", {}).setdefault("offsets", {})["7"] = cands7.index(furn_gid) // 32 * 32
            save.data = st; save.commit()
            _, _, rc_f = router.dispatch(203, save, game29.field(1, 7) + game29.field(2, furn_gid), game29.CODEC, {})
            self.assertEqual(rc_f, 0)
            self.assertIn(shop29.GOODS[furn_gid]["item_id"], save.reload()["dormitory"]["furniture_id_list"])

            st = save.reload()
            st["shop_runtime"]["offsets"]["7"] = cands7.index(medal_gid) // 32 * 32
            save.data = st; save.commit()
            _, _, rc_m = router.dispatch(203, save, game29.field(1, 7) + game29.field(2, medal_gid), game29.CODEC, {})
            self.assertEqual(rc_m, 0)
            self.assertIn(shop29.GOODS[medal_gid]["item_id"], save.reload()["medals"])

    def test_retcodes_and_refresh_paging(self):
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            # GOODS_NOT_EXIST (2)
            _, _, rc = router.dispatch(203, save, game29.field(1, 1) + game29.field(2, 9999999), game29.CODEC, {})
            self.assertEqual(rc, shop29.RET_GOODS_NOT_EXIST)

            # MONEY_LACK (4)
            st = save.reload(); st["main"]["mcoin"] = 0; save.data = st; save.commit()
            gp_gid = shop29._visible_goods_for_shelf(save.reload(), 9)[0]
            _, _, rc = router.dispatch(203, save, game29.field(1, 9) + game29.field(2, gp_gid), game29.CODEC, {})
            self.assertEqual(rc, shop29.RET_MONEY_LACK)

            # COUPON_LACK (11)
            st = save.reload(); st["main"]["mcoin"] = 50000; save.data = st; save.commit()
            _, _, rc = router.dispatch(203, save, game29.field(1, 9) + game29.field(2, gp_gid) + game29.field(5, 99999), game29.CODEC, {})
            self.assertEqual(rc, shop29.RET_COUPON_LACK)

            # Refresh fragment shelf switches to bulk
            before2 = shop29._visible_goods_for_shelf(save.reload(), 2)
            cmd, _, rc = router.dispatch(205, save, game29.field(1, 2), game29.CODEC, {})
            self.assertEqual((cmd, rc), (206, 0))
            after2 = shop29._visible_goods_for_shelf(save.reload(), 2)
            self.assertNotEqual(before2[0], after2[0])
            self.assertEqual(save.reload()["shop_runtime"]["refresh_counts"]["2"], 1)

    def test_mcoin_recharge_and_giftpack_purchase(self):
        from modules29 import core_login, recharge
        with tempfile.TemporaryDirectory() as td:
            save = _make_save(Path(td))
            st = save.reload(); st["main"]["mcoin"] = 0; save.data = st; save.commit()

            # 98 -> 99 GetProductListRsp contains 6 HCoin (type=1) + 6 MCoin (type=7)
            cmd, payload, rc = router.dispatch(98, save, b"", game29.CODEC, {})
            self.assertEqual((cmd, rc), (99, 0))
            prods = [game29.decode(b) for b in game29.decode(payload)[2]]
            mcoin_prods = [p for p in prods if p[3][0] == recharge.PRODUCT_MCOIN]
            self.assertEqual(len(mcoin_prods), 6)
            self.assertEqual(mcoin_prods[0][21][0], 60)

            # 905 BuyProductReq('local_mcoin_60') credits 10,000 mcoin (6-RMB easter egg)
            req = game29.field(1, "local_mcoin_60")
            cmd, _, rc = router.dispatch(905, save, req, game29.CODEC, {})
            self.assertEqual((cmd, rc), (906, 0))
            self.assertEqual(save.reload()["main"]["mcoin"], 10000)

            # 83 RechargeFinishNotify carries tag 11 = 10000 mcoin
            ncmd, npayload, nrc = recharge.recharge_notify(save, req, game29.CODEC)
            self.assertEqual((ncmd, nrc), (83, 0))
            self.assertEqual(game29.decode(npayload)[11][0], 10000)

            # 11 GetMainDataRsp exposes tag 29 = 10000 mcoin
            _, mpayload, _ = core_login.main_data(save, b"", game29.CODEC)
            self.assertEqual(game29.decode(mpayload)[29][0], 10000)

            # Now buying a GiftPack on shelf 9 succeeds
            cmd, _, rc = router.dispatch(203, save, game29.field(1, 9) + game29.field(2, shop29.CATALOG["aliases"]["710042"]), game29.CODEC, {})
            self.assertEqual((cmd, rc), (204, 0))
            self.assertEqual(save.reload()["main"]["mcoin"], 10000 - shop29.effective_price(shop29.GOODS[shop29.CATALOG["aliases"]["710042"]], 0)["mcoin"])


if __name__ == "__main__":
    unittest.main()
