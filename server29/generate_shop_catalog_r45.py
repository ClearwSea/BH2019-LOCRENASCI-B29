"""Build the R45 shop fixture from the R44c runtime archive and audited tables."""

import argparse
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import json
from pathlib import Path
import zipfile


FIRST_GOODS_ID = 800001
# JP 2.9 MiscData.UseAffixTitle is false. Keep the original ID gaps so
# saved shop selections and client links cannot point to another product.
TITLE_ONLY = frozenset({8002, 8202, 8301, 8302})
BASELINE_MEMBER = "server29/fixtures/shop_catalog.json"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "shop_catalog.json"
COINS = ("scoin", "hcoin", "mcoin")
MATERIAL_PRICES = {1: 2000, 2: 5000, 3: 15000, 4: 15000}
FRAGMENT_PRICES = {
    1: ("scoin", 15000, 250000),
    2: ("scoin", 25000, 400000),
    3: ("hcoin", 60, 1200),
}
EQUIPMENT_GOLD = {1: 10000, 2: 20000, 3: 50000}
EQUIPMENT_CRYSTALS = {"weapon": 280, "stigmata": 240}
WEAPON_TYPE_ORDER = ("Pistol", "katana", "Cannon", "Claymore", "Cross", "Fist", "Scythe")
STIGMATA_POSITION = ("Offensive", "Defensive", "Versatile")
STANDARD_TYPES = {"evo_material", "exp_material", "exp_item", "skill_item"}
CRYSTAL_IDS = {6001, 6002}
ADDED_GROWTH_IDS = (3000, 3103, 3105, 3106, 7223)
OTHER_ACTIVE_GROWTH_IDS = (5414, 7244, 7293, 8211, 8212)
SPECIAL_GROWTH_IDS = {903, 5414, 5559, 5561, 9003, 9004} | CRYSTAL_IDS
EXCLUDED_MATERIALS = {7266: "test_material", 7390: "unissued_coupon"}
# Each pair has the same immediate reward, delayed reward, and sale terms.
GIFT_EQUIVALENTS = {300058: 300046, 300059: 300047, 300070: 300068, 300071: 300069}


def table_index(tables, table, key="ID"):
    return {entry[key]: entry for entry in tables[table]}


def read_proposal(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        next(reader)
        return {
            int(item_id): (destination, kind, note)
            for destination, item_id, _, kind, _, _, note in reader
        }


def staged_materials(proposal, destination):
    return sorted(
        (iid for iid, (place, _, _) in proposal.items() if place == destination),
        key=lambda iid: int(proposal[iid][2].removeprefix("建议槽位 ")),
    )


def fixed_goods(item_id, kind, shelf, quantity, currency, amount):
    return {
        "id": 0,
        "item_id": item_id,
        "item_level": 1 if kind in EQUIPMENT_CRYSTALS else 0,
        "item_num": quantity,
        "kind": kind,
        "shelf": shelf,
        **{key: amount if key == currency else 0 for key in COINS},
        "cost_items": [],
        "max_buy_times": 0,
        "price_rate_id": 10,
        "discount": 10000,
        "coupon_type": 0,
    }


def first_price(row, currency, rates):
    rate_id = row["price_rate_id"]
    divisor = 1000 if rate_id == 2 else 100
    return max(1, row[currency] * rates["1"][str(rate_id)] // divisor * row["discount"] // 10000)


def sale_terms(offers, rates):
    """Choose the least expensive established offer in the preferred existing currency."""
    def key(offer):
        currency = next(key for key in COINS if offer[key])
        return (
            COINS.index(currency),
            Fraction(first_price(offer, currency, rates), offer["item_num"]),
            offer["item_num"],
            -offer["max_buy_times"],
            offer["id"],
        )

    return min(offers, key=key).copy()


def base_form(item_id, records, family_key, predecessors):
    parent = predecessors.get(item_id)
    while parent is not None and records[parent][family_key] == records[item_id][family_key]:
        item_id = parent
        parent = predecessors.get(item_id)
    return item_id


def build_catalog(baseline, tables, proposal):
    if "aliases" in baseline:
        raise ValueError("The generator requires the original R44c fixture")
    material_data = table_index(tables, "MaterialData")
    avatar_by_fragment = table_index(tables, "AvatarData", "avatarFragmentID")
    avatars = table_index(tables, "AvatarData", "avatarID")
    gifts = table_index(tables, "GiftPackData", "giftPackID")
    material_limits = baseline["material_limits"].copy()
    equip_max_lv = baseline["equip_max_lv"].copy()
    price_rates = baseline["price_rates"]
    if any(rates["10"] != 100 for rates in price_rates.values()):
        raise ValueError("R45 fixed prices require ShopGoodsPriceRate type 10 to be 100")

    baseline_by_item = defaultdict(list)
    for row in baseline["goods"].values():
        baseline_by_item[row["item_id"]].append(row)
    missing = set(baseline_by_item) - set(proposal)
    if missing:
        raise ValueError(f"Items missing from the R45 audit proposal: {sorted(missing)}")

    shelves = defaultdict(list)
    remapped_item = {}

    def add(row):
        shelves[row["shelf"]].append(row)

    def keep(iid, shelf, *, unlimited=False):
        row = sale_terms(baseline_by_item[iid], price_rates)
        row["shelf"] = shelf
        # JP ordinary tabs lack a bundle-coin price renderer. Use the
        # same numeric tier in crystals and bake existing discounts once.
        currency = next(key for key in COINS if row[key])
        price = first_price(row, currency, price_rates)
        if shelf == 5 and currency == "mcoin":
            row[currency] = 0
            currency = "hcoin"
        row.update(discount=10000, price_rate_id=10)
        row[currency] = price
        if unlimited or row["kind"] == "material":
            row["max_buy_times"] = 0
        add(row)

    core = staged_materials(proposal, "1 养成首页")
    advanced = staged_materials(proposal, "1 养成次页")
    growth = core + advanced + list(ADDED_GROWTH_IDS) + list(OTHER_ACTIVE_GROWTH_IDS)
    for iid in growth:
        material = material_data[iid]
        if iid in SPECIAL_GROWTH_IDS:
            keep(iid, 1, unlimited=True)
            continue
        add(fixed_goods(iid, "material", 1, 1, "scoin", MATERIAL_PRICES[material["rarity"]]))
        material_limits[str(iid)] = material["quantityLimit"] or 999999

    # Keep the proposed 32 single-item offers as the first page.
    for iid in core:
        if iid not in CRYSTAL_IDS:
            price = MATERIAL_PRICES[material_data[iid]["rarity"]]
            add(fixed_goods(iid, "material", 1, 10, "scoin", price * 10))

    fragments = sorted(
        (avatar_by_fragment[iid] for iid, (place, _, _) in proposal.items() if place == "2 角色碎片"),
        key=lambda row: (row["unlockStar"], row["classID"], row["avatarID"]),
    )
    for quantity, column in ((1, 1), (20, 2)):
        for avatar in fragments:
            price = FRAGMENT_PRICES[avatar["unlockStar"]]
            add(fixed_goods(avatar["avatarFragmentID"], "fragment", 2, quantity, price[0], price[column]))

    for kind, shelf, table, family in (
        ("weapon", 3, "WeaponData", "weaponMainID"),
        ("stigmata", 4, "StigmataData", "stigmataMainID"),
    ):
        records = table_index(tables, table)
        predecessors = {row["evoID"]: row["ID"] for row in records.values() if row["evoID"]}
        source_ids = [iid for iid, (_, group, _) in proposal.items() if group == kind]
        for iid in source_ids:
            remapped_item[iid] = base_form(iid, records, family, predecessors)
        equipment_ids = {remapped_item[iid] for iid in source_ids}
        if kind == "weapon":
            def equipment_order(row):
                return (WEAPON_TYPE_ORDER.index(row["weaponType"]), row["rarity"], row["ID"])
        else:
            def equipment_order(row):
                return (
                    row["setID"] == 0,
                    row["setID"] or row["ID"],
                    STIGMATA_POSITION.index(row["equipmentType"]),
                    row["ID"],
                )

        for row in sorted((records[iid] for iid in equipment_ids), key=equipment_order):
            iid, stars = row["ID"], row["rarity"]
            currency, price = ("scoin", EQUIPMENT_GOLD[stars]) if stars in EQUIPMENT_GOLD else (
                "hcoin", EQUIPMENT_CRYSTALS[kind]
            )
            if stars not in EQUIPMENT_GOLD and stars != 4:
                raise ValueError(f"Unsupported initial rarity {stars} for equipment {iid}")
            add(fixed_goods(iid, kind, shelf, 1, currency, price))
            equip_max_lv[str(iid)] = {"kind": kind, "max_lv": row["maxLv"]}

    def dress_order(iid):
        targets = baseline["dress_avatars"][str(iid)]
        return min((avatars[aid]["classID"], aid) for aid in targets), iid

    dress_ids = (iid for iid, (_, kind, _) in proposal.items() if kind == "dress")
    for iid in sorted(dress_ids, key=dress_order):
        keep(iid, 5)

    for kind in ("furniture", "medal"):
        for iid in sorted(iid for iid, (_, group, _) in proposal.items() if group == kind):
            keep(iid, 7)

    gameplay = sorted(iid for iid, (place, _, _) in proposal.items() if place == "8 玩法家园")
    for iid in gameplay:
        keep(iid, 8)

    # Historical items remain available while their consumers are being audited.
    # Mirrors are grouped after other mementos and separate from finished equipment.
    handled_materials = set(growth) | set(gameplay) | set(EXCLUDED_MATERIALS)
    historical = [
        iid for iid, (_, kind, _) in proposal.items()
        if kind == "material" and iid not in handled_materials
    ]
    for iid in sorted(historical, key=lambda iid: (material_data[iid]["ItemType"].endswith("_mirror"), iid)):
        if material_data[iid]["ItemType"] in STANDARD_TYPES:
            price = MATERIAL_PRICES[material_data[iid]["rarity"]]
            add(fixed_goods(iid, "material", 8, 1, "scoin", price))
        else:
            keep(iid, 7)

    for iid in sorted(iid for iid, (_, kind, _) in proposal.items() if kind == "giftpack"):
        if iid in GIFT_EQUIVALENTS:
            target = GIFT_EQUIVALENTS[iid]
            for field in ("immediateReward", "extraRewardDays", "extraRewardID", "extraRewardMailID", "MainRewarMatrixList"):
                if gifts[iid][field] != gifts[target][field]:
                    raise ValueError(f"Gift packs {iid} and {target} differ in {field}")
            old_sale = sale_terms(baseline_by_item[iid], price_rates)
            new_sale = sale_terms(baseline_by_item[target], price_rates)
            for field in (*COINS, "cost_items", "price_rate_id", "discount", "coupon_type"):
                if old_sale[field] != new_sale[field]:
                    raise ValueError(f"Gift packs {iid} and {target} differ in sale terms")
            remapped_item[iid] = target
            continue
        keep(iid, 9, unlimited=True)

    goods = {}
    new_specs = defaultdict(dict)
    reserved = {row["ID"] for row in tables["ShopGoodsData"]} | set(map(int, baseline["goods"]))
    gid = FIRST_GOODS_ID
    for shelf in sorted(shelves):
        for row in shelves[shelf]:
            while gid in reserved:
                gid += 1
            if row["kind"] == "material" and row["item_id"] in TITLE_ONLY:
                gid += 1
                continue
            row["id"] = gid
            goods[str(gid)] = row
            new_specs[row["item_id"]][row["item_num"]] = gid
            gid += 1

    aliases = {}
    excluded = Counter()
    for old_gid, old in baseline["goods"].items():
        iid = old["item_id"]
        if old["kind"] == "material" and iid in TITLE_ONLY:
            excluded["affix_title_disabled"] += 1
            continue
        if iid in EXCLUDED_MATERIALS:
            excluded[EXCLUDED_MATERIALS[iid]] += 1
            continue
        specs = new_specs[remapped_item.get(iid, iid)]
        aliases[old_gid] = specs.get(old["item_num"], specs[min(specs)])

    return {
        **baseline,
        "source": "JP 2.9 R44c runtime catalog and APK shop tables, curated for R45",
        "meta": {
            **baseline["meta"],
            "total_kept": len(goods),
            "kept_by_shelf": dict(Counter(str(row["shelf"]) for row in goods.values())),
            "r45_excluded_old_goods": dict(excluded),
        },
        "shelves": [
            {**shelf, "text_map_name": f"BH2019_Shop_{shelf['shop_id']}"}
            for shelf in baseline["shelves"]
        ],
        "goods": goods,
        "aliases": aliases,
        "material_limits": material_limits,
        "equip_max_lv": equip_max_lv,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="R44c server29-runtime.zip")
    parser.add_argument("--tables", type=Path, required=True, help="Tables extracted by the R45 audit")
    parser.add_argument("--proposal", type=Path, required=True, help="R45 audit proposal.csv")
    parser.add_argument("--output", type=Path, default=FIXTURE)
    args = parser.parse_args()
    with zipfile.ZipFile(args.baseline) as runtime:
        baseline = json.loads(runtime.read(BASELINE_MEMBER))
    tables = json.loads(args.tables.read_bytes())
    payload = build_catalog(baseline, tables, read_proposal(args.proposal))
    output = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    args.output.write_text(output, encoding="utf-8", newline="\n")
    print(f"Wrote {len(payload['goods'])} offers and {len(payload['aliases'])} aliases to {args.output}")


if __name__ == "__main__":
    main()
