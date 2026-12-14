"""Compile JP 2.9 acquisition links from the same offers as the server."""
from collections import Counter

TABLES = {"MaterialData": ("material", None), "AvatarFragmentData": ("fragment", None),
          "WeaponData": ("weapon", "weaponMainID"), "StigmataData": ("stigmata", "stigmataMainID")}


def link_sources(tables, catalog, label):
    shelves = {r["shop_id"]: r for r in catalog["shelves"]}
    goods = catalog["goods"]
    offers = {}
    for row in sorted(goods.values(), key=lambda r: r["item_num"]):
        offers.setdefault((row["kind"], row["item_id"]), row)
    counts = Counter()
    for table, (kind, family) in TABLES.items():
        rows = tables[table]["itemList"]
        by_family = {}
        if family:
            for r in rows:
                if r[family] and (kind, r["ID"]) in offers:
                    by_family[r[family]] = offers[kind, r["ID"]]
        for r in rows:
            iid = r["ID"]
            target = offers.get((kind, iid)) or by_family.get(r.get(family))
            sources = r["comeFromList"]
            other = [s for s in sources if not s.startswith('<type="17|')]
            counts["old_links"] += len(sources) - len(other)
            suffix = ""
            if not target and kind == "material" and iid in (130609, 130707):
                target = offers[kind, {130609:7080, 130707:7087}[iid]]
                suffix = "（道具箱）"
            if target:
                shelf = shelves[target["shelf"]]
                st, gid = shelf["shop_type"], target["id"]
                if family and iid != target["item_id"]:
                    suffix = "（基础形态）"
                key = f'BH2019_From_{table}_{iid}'
                label(key, shelf["shop_name"] + suffix)
                other.insert(0, f'<type="17|{st};{gid}" text="{key}"/>')
                counts[table] += 1
                if kind == "material" and r["quickBuyType"] == 2:
                    r.update(shopType=st, idShopGoods=gid, quickBuyConfirm=1)
                    counts["quick"] += 1
            elif kind == "material" and r["quickBuyType"] == 2:
                # 201 is the client shortcut to the separate gift mall.
                gid = catalog["aliases"].get(str(r["idShopGoods"]), r["idShopGoods"])
                if r["shopType"] != 201 or goods[str(gid)]["shelf"] != 9:
                    raise ValueError(f"unresolved shortcut {iid}")
                r["idShopGoods"] = gid
                counts["gift_quick"] += 1
            elif len(other) != len(sources):
                counts["unmapped"] += 1
            r["comeFromList"] = other
    return dict(counts)
