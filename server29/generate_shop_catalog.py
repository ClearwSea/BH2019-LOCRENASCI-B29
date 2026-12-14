"""Generate cleaned JP 2.9 Shop catalog (Plan A: 9 shelves) from v29-excel.cab."""
import json
import sys
from collections import Counter
import dev_paths29
from pathlib import Path

sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy

SOURCE = dev_paths29.WORK / 'bh3-2019-build/p10b3/overlay-r28d-shop/members/r2a3-v2-excel.assets'
OUT = Path(__file__).resolve().parent / "fixtures" / "shop_catalog.json"

WANT_TABLES = {
    "ShopGoodsData",
    "ShopGoodsPriceRate",
    "GiftPackData",
    "RewardData",
    "MaterialData",
    "WeaponData",
    "StigmataData",
    "AvatarData",
    "AvatarFragmentData",
    "DressData",
    "DormitoryFurnitureData",
    "MedalData",
}

SHELF_DEFS = [
    {"shop_id": 1, "text_map_name": "ShopName1", "shop_name": "养成材料", "icon": "SpriteOutput/MaterialIcons/1001", "shop_type": 1, "sort_priority": 1},
    {"shop_id": 2, "text_map_name": "Menu_Fragment", "shop_name": "角色碎片", "icon": "SpriteOutput/MaterialIcons/1002", "shop_type": 5, "sort_priority": 2},
    {"shop_id": 3, "text_map_name": "Menu_Weapon", "shop_name": "武器", "icon": "SpriteOutput/MaterialIcons/9004", "shop_type": 4, "sort_priority": 3},
    {"shop_id": 4, "text_map_name": "Menu_Stigmata", "shop_name": "圣痕", "icon": "SpriteOutput/MaterialIcons/8001", "shop_type": 8, "sort_priority": 4},
    {"shop_id": 5, "text_map_name": "ShopName19", "shop_name": "服饰", "icon": "SpriteOutput/MaterialIcons/1003", "shop_type": 11, "sort_priority": 5},
    {"shop_id": 6, "text_map_name": "ShopName7", "shop_name": "置换空间", "icon": "SpriteOutput/MaterialIcons/8004", "shop_type": 7, "sort_priority": 6},
    {"shop_id": 7, "text_map_name": "ShopName3", "shop_name": "活动纪念", "icon": "SpriteOutput/MaterialIcons/7002", "shop_type": 3, "sort_priority": 7},
    {"shop_id": 8, "text_map_name": "ShopName8", "shop_name": "玩法道具", "icon": "SpriteOutput/MaterialIcons/1004", "shop_type": 9, "sort_priority": 8},
    {"shop_id": 9, "text_map_name": "ShopName27", "shop_name": "礼包商店", "icon": "SpriteOutput/MaterialIcons/1005", "shop_type": 24, "sort_priority": 9},
]

GAMEPLAY_MAT_TYPES = frozenset({"gacha_item", "currency_only", "speedup", "buildspeedup"})


def _extract_reward(row: dict) -> dict:
    items = []
    for i in range(1, 7):
        iid = int(row.get(f"RewardItem{i}ID", 0) or 0)
        num = int(row.get(f"RewardItem{i}Num", 0) or 0)
        lv = int(row.get(f"RewardItem{i}Level", 0) or 0)
        if iid > 0 and num > 0:
            items.append([iid, lv, num])
    return {
        "exp": int(row.get("RewardExp", 0) or 0),
        "hcoin": int(row.get("RewardHCoin", 0) or 0),
        "scoin": int(row.get("RewardSCoin", 0) or 0),
        "stamina": int(row.get("RewardStamina", 0) or 0),
        "items": items,
    }


def main():
    tables = {}
    for obj in UnityPy.load(str(SOURCE)).objects:
        if obj.type.name == "MonoBehaviour" and obj.peek_name() in WANT_TABLES:
            t = obj.read_typetree()
            tables[t["m_Name"]] = t.get("itemList", [])
    missing = WANT_TABLES - set(tables)
    if missing:
        raise ValueError(f"missing tables: {sorted(missing)}")

    mats = {int(r["ID"]): r for r in tables["MaterialData"]}
    weps = {int(r["ID"]): r for r in tables["WeaponData"]}
    stigs = {int(r["ID"]): r for r in tables["StigmataData"]}
    frags = {int(r["ID"]): r for r in tables["AvatarFragmentData"]}
    dresses_raw = {int(r["dressID"]): r for r in tables["DressData"]}
    furns = {int(r["FurnitureID"]): r for r in tables["DormitoryFurnitureData"]}
    medals = {int(r["medalID"]): r for r in tables["MedalData"]}
    gifts_raw = {int(r["giftPackID"]): r for r in tables["GiftPackData"]}
    rewards_raw = {int(r["RewardID"]): r for r in tables["RewardData"]}
    avatars = {int(r["avatarID"]): r for r in tables["AvatarData"]}

    frag_to_avatar = {
        int(a["avatarFragmentID"]): int(a["avatarID"])
        for a in tables["AvatarData"]
        if int(a.get("avatarFragmentID", 0) or 0) > 0
    }

    dress_avatars = {}
    for did, r in dresses_raw.items():
        alist = r.get("avatarIDList", [])
        if isinstance(alist, str):
            parsed = [int(x) for x in alist.split(",") if x and x != "0"]
        else:
            parsed = [int(x) for x in alist if int(x) != 0]
        valid = [aid for aid in parsed if aid in avatars]
        if valid:
            dress_avatars[str(did)] = valid

    price_rates = {}
    for r in sorted(tables["ShopGoodsPriceRate"], key=lambda x: int(x["BuyTimes"])):
        bt = int(r["BuyTimes"])
        price_rates[str(bt)] = {
            str(pt): int(r.get(f"PriceType{pt}", 100) or 100)
            for pt in range(1, 11)
        }

    excluded = Counter()
    kept_by_shelf = Counter()
    goods = {}
    used_gift_packs = set()
    used_materials = set()
    used_equip = set()
    used_furns = set()

    for r in sorted(tables["ShopGoodsData"], key=lambda x: int(x["ID"])):
        gid = int(r["ID"])
        iid = int(r["ItemID"])
        inum = int(r["ItemNum"])
        ilv = int(r.get("ItemLevel", 0) or 0)
        if inum <= 0:
            excluded["zero_num"] += 1
            continue
        if r.get("ProductName"):
            excluded["iap_product"] += 1
            continue
        h = int(r.get("HCoinCost", 0) or 0)
        s = int(r.get("SCoinCost", 0) or 0)
        m = int(r.get("MCoinCost", 0) or 0)
        cost_items = []
        bad_cost = False
        for i in range(1, 6):
            cid = int(r.get(f"CostItemId{i}", 0) or 0)
            cnum = int(r.get(f"CostItemNum{i}", 0) or 0)
            if cid > 0 and cnum > 0:
                if cid not in mats:
                    bad_cost = True
                    break
                cost_items.append([cid, cnum])
        if bad_cost:
            excluded["invalid_cost_item"] += 1
            continue
        if h == 0 and s == 0 and m == 0 and not cost_items:
            excluded["zero_cost"] += 1
            continue
        if h > 0 and s > 0:
            excluded["dual_h_plus_s"] += 1
            continue

        # Classify target item
        kind = None
        shelf = None
        if iid in mats:
            kind = "material"
            used_materials.add(iid)
            mt = str(mats[iid].get("ItemType", "") or "")
            if mt in GAMEPLAY_MAT_TYPES:
                shelf = 8
            elif mt in ("weapon_mirror", "stigmata_mirror"):
                shelf = 1
            elif iid >= 7000:
                shelf = 7
            else:
                shelf = 1
        elif iid in frags and iid in frag_to_avatar:
            kind = "fragment"
            shelf = 2
        elif iid in weps and not int(weps[iid].get("IsDelete", 0) or 0):
            kind = "weapon"
            shelf = 3
            used_equip.add(iid)
        elif iid in stigs and not int(stigs[iid].get("IsDelete", 0) or 0):
            kind = "stigmata"
            shelf = 4
            used_equip.add(iid)
        elif iid in dresses_raw and str(iid) in dress_avatars:
            kind = "dress"
            shelf = 5
        elif iid in furns:
            kind = "furniture"
            shelf = 7
            used_furns.add(iid)
        elif iid in medals:
            kind = "medal"
            shelf = 7
        elif iid in gifts_raw:
            gp = gifts_raw[iid]
            if (gp.get("giftPackPicPath") or "").strip().lower().endswith("/test02"):
                excluded["giftpack_test02"] += 1
                continue
            ir = int(gp.get("immediateReward", 0) or 0)
            if ir not in rewards_raw:
                excluded["giftpack_missing_reward"] += 1
                continue
            kind = "giftpack"
            shelf = 9
            used_gift_packs.add(iid)
        else:
            excluded["unmatched_item"] += 1
            continue

        goods[str(gid)] = {
            "id": gid,
            "item_id": iid,
            "item_level": ilv,
            "item_num": inum,
            "kind": kind,
            "shelf": shelf,
            "hcoin": h,
            "scoin": s,
            "mcoin": m,
            "cost_items": cost_items,
            "max_buy_times": int(r.get("MaxBuyTimes", 0) or 0),
            "price_rate_id": int(r.get("PriceRateID", 10) or 10),
            "discount": int(r.get("Discount", 10000) or 10000),
            "coupon_type": int(r.get("CouponType", 0) or 0),
        }
        kept_by_shelf[str(shelf)] += 1

    gift_packs = {}
    for gpid in sorted(used_gift_packs):
        gp = gifts_raw[gpid]
        ir = int(gp.get("immediateReward", 0) or 0)
        rew = _extract_reward(rewards_raw[ir])
        for iid, _, _ in rew["items"]:
            if iid in mats:
                used_materials.add(iid)
            elif iid in weps or iid in stigs:
                used_equip.add(iid)
            elif iid in furns:
                used_furns.add(iid)
        gift_packs[str(gpid)] = {
            "id": gpid,
            "immediate_reward_id": ir,
            "reward": rew,
        }

    # Include all cost item material limits too
    for g in goods.values():
        for cid, _ in g["cost_items"]:
            used_materials.add(cid)

    material_limits = {
        str(mid): int(mats[mid].get("quantityLimit", 999999) or 999999)
        for mid in sorted(used_materials)
        if mid in mats
    }
    equip_max_lv = {}
    for eid in sorted(used_equip):
        if eid in weps:
            equip_max_lv[str(eid)] = {"kind": "weapon", "max_lv": int(weps[eid].get("maxLv", 50) or 50)}
        elif eid in stigs:
            equip_max_lv[str(eid)] = {"kind": "stigmata", "max_lv": int(stigs[eid].get("maxLv", 50) or 50)}

    furniture_limits = {
        str(fid): int(furns[fid].get("KeepLimit", 99) or 99)
        for fid in sorted(used_furns)
        if fid in furns
    }

    payload = {
        "source": "JP 2.9 overlay-r28d-shop r2a3-v2-excel.assets (Plan A + R28d direct currency)",
        "meta": {
            "total_raw": len(tables["ShopGoodsData"]),
            "total_kept": len(goods),
            "excluded": dict(excluded),
            "kept_by_shelf": dict(sorted(kept_by_shelf.items(), key=lambda x: int(x[0]))),
        },
        "shelves": SHELF_DEFS,
        "goods": goods,
        "price_rates": price_rates,
        "gift_packs": gift_packs,
        "dress_avatars": dress_avatars,
        "fragment_avatars": {str(k): v for k, v in sorted(frag_to_avatar.items())},
        "material_limits": material_limits,
        "equip_max_lv": equip_max_lv,
        "furniture_limits": furniture_limits,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf8")
    print(f"Wrote {OUT} ({OUT.stat().st_size:,} bytes)")
    print("META:", json.dumps(payload["meta"], ensure_ascii=False))


if __name__ == "__main__":
    main()
