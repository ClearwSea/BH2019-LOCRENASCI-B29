"""Local 2.9 shop, GM shelves and gift mall."""
from modules29.resource_recovery import equipment_limit
from collections import Counter
from copy import deepcopy
from modules29 import daily, presets_gm
import json
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "shop_catalog.json"
CATALOG = json.loads(CATALOG_PATH.read_text(encoding="utf8"))

SHELVES = {int(s["shop_id"]): s for s in CATALOG["shelves"]}
GOODS = {int(k): v for k, v in CATALOG["goods"].items()}
PRICE_RATES = CATALOG["price_rates"]
GIFT_PACKS = {int(k): v for k, v in CATALOG["gift_packs"].items()}
DRESS_AVATARS = {int(k): v for k, v in CATALOG["dress_avatars"].items()}
FRAGMENT_AVATARS = {int(k): int(v) for k, v in CATALOG["fragment_avatars"].items()}
MATERIAL_LIMITS = {int(k): int(v) for k, v in CATALOG["material_limits"].items()}
EQUIP_MAX_LV = {int(k): v for k, v in CATALOG["equip_max_lv"].items()}
FURNITURE_LIMITS = {int(k): int(v) for k, v in CATALOG["furniture_limits"].items()}

# Exact JP 2.9 BuyGoodsRsp.Retcode enum
RET_SUCC = 0
RET_FAIL = 1
RET_GOODS_NOT_EXIST = 2
RET_BUY_TIMES_LACK = 3
RET_MONEY_LACK = 4
RET_EQUIPMENT_FULL = 5
RET_COUPON_ERROR = 10
RET_COUPON_LACK = 11

PERMANENT_KINDS = frozenset({"dress", "furniture", "medal"})
PAGE_SIZE = 32
MAX_MANUAL_REFRESH = 99


def _today_str() -> str:
    return daily.business_date().isoformat()


def _ensure_runtime(state: dict) -> dict:
    rt = state.setdefault("shop_runtime", {})
    today = _today_str()
    # Pre-migration saves used the local calendar day. During 00:00–04:00
    # retain purchases and the page until the first business-day boundary.
    previous = rt.get("day")
    if "business_day_v1" not in rt and previous and previous > today:
        rt["day"] = today
    elif previous is None or previous < today:
        rt["day"] = today
        rt["daily_records"] = {}
        rt["refresh_counts"] = {}
    rt["business_day_v1"] = True
    rt.setdefault("daily_records", {})
    rt.setdefault("permanent_records", {})
    rt.setdefault("offsets", {})
    rt.setdefault("refresh_counts", {})
    if not rt.get("catalog45"):
        # Only migrate permanent receipts. Consumable history is never a quota.
        records = rt["permanent_records"]
        for old, count in list(records.items()):
            target = CATALOG.get("aliases", {}).get(old)
            if target in GOODS and GOODS[target]["kind"] in PERMANENT_KINDS:
                key = str(target)
                records[key] = max(records.get(key, 0), count)
        rt["catalog45"] = True
    return rt


def _shelf_candidates(sid: int) -> list[int]:
    # JSON order is the curator's display order, independent of old product IDs.
    return [gid for gid, g in GOODS.items() if g["shelf"] == sid]


_CANDIDATES_CACHE = {sid: _shelf_candidates(sid) for sid in SHELVES}


def _pages(state, sid, catalog=None):
    from modules29 import gm_shop29
    goods = _CANDIDATES_CACHE.get(sid, [])
    if sid in (3, 4, 6):
        pins = gm_shop29.shelf_goods(state, (catalog or {}).get("gm_prototype") or {}, sid)
        if sid == 6:
            return [list(dict.fromkeys(pins))]
        goods = list(dict.fromkeys([*pins, *goods]))
    if sid == 2:
        return [[gid for gid in goods if GOODS[gid]["item_num"] == qty] for qty in (1, 20)]
    if sid == 4:
        # Promoting one piece also moves its set so an entire suit stays together.
        groups = {}
        for gid in goods:
            item = GOODS[gid]["item_id"]
            set_id = presets_gm.ROWS["StigmataData"][item]["setID"]
            groups.setdefault(set_id or -item, []).append(gid)
        pages = [[]]
        for group in groups.values():
            if len(pages[-1]) + len(group) > PAGE_SIZE:
                pages.append([])
            pages[-1].extend(group)
        return pages
    return [goods[i:i+PAGE_SIZE] for i in range(0, len(goods), PAGE_SIZE)] or [[]]


def _page_index(state, sid, pages):
    offset = state.get("shop_runtime", {}).get("offsets", {}).get(str(sid), 0)
    return (int(offset) // PAGE_SIZE) % len(pages)


def _visible_goods_for_shelf(state: dict, sid: int, catalog: dict | None = None) -> list[int]:
    pages = _pages(state, sid, catalog)
    # Native acquisition links resolve GIDs in the cached 202 list. Rotate
    # groups to the front on refresh, keeping each target present exactly once.
    index = _page_index(state, sid, pages)
    return [gid for group in pages[index:] + pages[:index] for gid in group]


def _is_dress_owned(state: dict, dress_id: int) -> bool:
    targets = DRESS_AVATARS.get(dress_id, [])
    if not targets:
        return False
    avatars = {a["id"]: a for a in state.get("avatars", [])}
    return any(dress_id in avatars.get(aid, {}).get("dress_list", []) for aid in targets)


def _is_medal_owned(state: dict, medal_id: int) -> bool:
    return medal_id in state.get("medals", [])


def _buy_count(state: dict, sid: int, gid: int) -> int:
    row = GOODS.get(gid)
    if row is None:
        return 0
    rt = state.get("shop_runtime", {})
    kind = row["kind"]
    if kind in PERMANENT_KINDS or row.get("permanent"):
        rec = int(rt.get("permanent_records", {}).get(str(gid), 0))
        if kind == "dress" and _is_dress_owned(state, row["item_id"]):
            return max(rec, max(1, row["max_buy_times"]))
        if kind == "medal" and _is_medal_owned(state, row["item_id"]):
            return max(rec, max(1, row["max_buy_times"]))
        return rec
    return int(rt.get("daily_records", {}).get(f"{sid}:{gid}", 0))


def effective_price(row: dict, buy_times: int) -> dict:
    """Compute effective JP 2.9 price applying ShopGoodsPriceRate and Discount."""
    pr_id = int(row.get("price_rate_id", 10) or 10)
    disc = int(row.get("discount", 10000) or 10000)
    step = str(min(max(buy_times + 1, 1), 100))
    rate_row = PRICE_RATES.get(step) or PRICE_RATES.get("1") or {}
    rate = int(rate_row.get(str(pr_id), 100))
    base = 1000 if pr_id == 2 else 100

    def _scale(val: int) -> int:
        if val <= 0:
            return 0
        scaled = (val * rate // base) * disc // 10000
        return max(1, scaled)

    return {
        "hcoin": _scale(int(row.get("hcoin", 0))),
        "scoin": _scale(int(row.get("scoin", 0))),
        "mcoin": _scale(int(row.get("mcoin", 0))),
        "cost_items": [[cid, _scale(cnum)] for cid, cnum in row.get("cost_items", []) if cid > 0 and cnum > 0],
    }


def _toolbar_currencies(slots: list[int]) -> list[int]:
    seen = []
    for gid in slots:
        row = GOODS.get(gid)
        if not row:
            continue
        for cid, _ in row.get("cost_items", []):
            if cid not in seen:
                seen.append(cid)
            if len(seen) >= 4:
                return seen
    return seen


def _encode_shop(state: dict, sid: int, c, catalog: dict | None = None) -> bytes | None:
    meta = SHELVES.get(sid)
    if not meta:
        return None
    pages = _pages(state, sid, catalog)
    slots = _visible_goods_for_shelf(state, sid, catalog)
    if not slots:
        return None
    rt = state.get("shop_runtime", {})
    can_refresh = len(pages) > 1
    refreshes = int(rt.get("refresh_counts", {}).get(str(sid), 0)) if can_refresh else 0
    max_refresh = MAX_MANUAL_REFRESH if can_refresh else 0

    goods_wire = b""
    for idx, gid in enumerate(slots):
        cnt = _buy_count(state, sid, gid) if GOODS[gid]["max_buy_times"] else 0
        g_entry = (
            c.field(1, gid)
            + c.field(2, cnt)
            + c.field(3, 0)
            + c.field(4, 0)
            + c.field(11, idx + 1)
        )
        goods_wire += c.field(5, g_entry)

    currencies = _toolbar_currencies(slots)
    shop_wire = (
        c.field(1, sid)
        + c.field(2, 1)  # is_open
        + c.field(3, meta["text_map_name"])
        + c.field(4, meta["icon"])
        + goods_wire
        + c.field(6, 0)  # next_auto_refresh_time
        + c.field(7, refreshes)
        + c.field(8, 0)  # refresh_item (free page-flip)
        + c.field(9, 0)  # next_refresh_cost
        + c.field(10, max_refresh)
        + c.field(11, meta["shop_type"])
        + b"".join(c.field(12, cid) for cid in currencies)
        + c.field(14, meta["shop_name"])
        + c.field(15, 1)  # unlock_level
        + b"".join(c.field(16, gid) for gid in slots)
        + c.field(19, 0)  # is_hot
        + c.field(21, 0)  # is_double_confirm
        + c.field(22, 1)  # is_show
        + c.field(23, meta["sort_priority"])
        + b"".join(c.field(24, cid) for cid in currencies)
    )
    return shop_wire


def _inventory(state: dict) -> dict[int, dict]:
    return {item["id"]: item for item in state.setdefault("materials", [])}


def _grant_material(state: dict, item_id: int, num: int) -> None:
    inv = _inventory(state)
    limit = MATERIAL_LIMITS.get(item_id, 999999)
    existing = inv.get(item_id)
    cur = existing["num"] if existing else 0
    if cur + num > limit:
        raise ValueError("material_limit")
    if existing:
        existing["num"] = cur + num
    else:
        state["materials"].append({"id": item_id, "num": num})


def _grant_equipment(state: dict, kind: str, item_id: int, level: int, num: int) -> None:
    cap = int(equipment_limit(state))
    weapons = state.setdefault("weapons", [])
    stigmata = state.setdefault("stigmata", [])
    if len(weapons) + len(stigmata) + num > cap:
        raise ValueError("equipment_full")
    max_lv = EQUIP_MAX_LV.get(item_id, {}).get("max_lv", 50)
    lv = min(max(level or 1, 1), max_lv)
    used = max((x["unique_id"] for key in ("weapons", "stigmata") for x in state[key]), default=0)
    if used + num > 0xFFFFFFFF:
        raise ValueError("uid_exhausted")
    target = weapons if kind == "weapon" else stigmata
    for i in range(1, num + 1):
        target.append({"id": item_id, "unique_id": used + i, "level": lv, "exp": 0})


def _grant_fragment(state: dict, frag_id: int, num: int) -> None:
    aid = FRAGMENT_AVATARS.get(frag_id)
    if not aid:
        raise ValueError("unknown_fragment")
    avatars = state.setdefault("avatars", [])
    existing = next((a for a in avatars if a["id"] == aid), None)
    if existing is None:
        existing = {"id": aid, "star": 0, "level": 1, "exp": 0, "fragment": 0, "weapon_unique_id": 0}
        avatars.append(existing)
    if int(existing.get("fragment", 0)) + num > 9999:
        raise ValueError("fragment_limit")
    existing["fragment"] = int(existing.get("fragment", 0)) + num


def _grant_dress(state: dict, dress_id: int) -> None:
    targets = DRESS_AVATARS.get(dress_id)
    if not targets:
        raise ValueError("unknown_dress")
    if _is_dress_owned(state, dress_id):
        raise ValueError("dress_owned")
    avatars = state.setdefault("avatars", [])
    by_id = {a["id"]: a for a in avatars}
    for aid in targets:
        av = by_id.get(aid)
        if av is None:
            av = {"id": aid, "star": 0, "level": 1, "exp": 0, "fragment": 0, "weapon_unique_id": 0}
            avatars.append(av)
            by_id[aid] = av
        dlist = av.setdefault("dress_list", [])
        if dress_id not in dlist:
            dlist.append(dress_id)


def _grant_furniture(state: dict, furn_id: int, num: int) -> None:
    from modules29.home_full import _furniture_count
    dorm = state.setdefault("dormitory", {})
    depot = dorm.setdefault("depot", {})
    cur = int(depot.get(str(furn_id), 0))
    limit = FURNITURE_LIMITS.get(furn_id, 99)
    if limit and _furniture_count(dorm, furn_id) + num > limit:
        raise ValueError("furniture_limit")
    depot[str(furn_id)] = cur + num
    for field in ("furniture_id_list", "has_unlock_furniture_id_list"):
        ids = dorm.setdefault(field, [])
        if furn_id not in ids:
            ids.append(furn_id)


def _grant_medal(state: dict, medal_id: int) -> None:
    medals = state.setdefault("medals", [])
    if medal_id in medals:
        raise ValueError("medal_owned")
    medals.append(medal_id)


def _grant_single_item(state: dict, kind: str, item_id: int, level: int, num: int) -> None:
    if kind == "material":
        _grant_material(state, item_id, num)
    elif kind in ("weapon", "stigmata"):
        _grant_equipment(state, kind, item_id, level, num)
    elif kind == "fragment":
        _grant_fragment(state, item_id, num)
    elif kind == "dress":
        _grant_dress(state, item_id)
    elif kind == "furniture":
        _grant_furniture(state, item_id, num)
    elif kind == "medal":
        _grant_medal(state, item_id)
    elif kind == "giftpack":
        gp = GIFT_PACKS.get(item_id)
        if not gp:
            raise ValueError("unknown_giftpack")
        rew = gp["reward"]
        main = state["main"]
        for _ in range(num):
            from modules29 import resource_recovery
            if rew.get("exp"):
                resource_recovery.grant_captain_exp(main, rew["exp"])
            for key in ("hcoin", "scoin", "stamina"):
                amount = rew.get(key, 0)
                if amount:
                    cap = main.get("scoin_limit", 100_000_000) if key == "scoin" else 0xffffffff
                    if main.get(key, 0) + amount > cap:
                        raise ValueError("gift capacity")
                    main[key] = main.get(key, 0) + amount
            from modules29.story_missions import record_acquisition
            for sub_id, sub_lv, sub_num in rew.get("items", []):
                record_acquisition(state, sub_id, sub_num)
                if sub_id in EQUIP_MAX_LV:
                    _grant_equipment(state, EQUIP_MAX_LV[sub_id]["kind"], sub_id, sub_lv, sub_num)
                elif sub_id in FRAGMENT_AVATARS:
                    _grant_fragment(state, sub_id, sub_num)
                elif sub_id in DRESS_AVATARS:
                    if not _is_dress_owned(state, sub_id):
                        _grant_dress(state, sub_id)
                elif sub_id in FURNITURE_LIMITS:
                    _grant_furniture(state, sub_id, sub_num)
                else:
                    _grant_material(state, sub_id, sub_num)
    else:
        raise ValueError(f"unsupported_kind:{kind}")


def _read_shop_state(save):
    with save.lock:
        state = deepcopy(save.reload())
        before = deepcopy(state.get("shop_runtime"))
        if _ensure_runtime(state) != before:
            previous = save.data
            save.data = state
            try:
                save.commit()
            except Exception:
                save.data = previous
                raise
        return state


def shop_list(save, body, c, catalog):
    """GetShopListReq (201) -> GetShopListRsp (202).
    Only shelves 1..8 (StorageDataItemBase-backed goods) belong in ShopPageContext;
    shelf 9 (GiftPackData, SHOP_TYPE_GIFT_PACK=24) belongs strictly in GetShoppingMallListRsp (1653)
    so MonoShopStoreTab.IsGoodsSellOutOrOwner never NREs on GiftPackData IDs.
    """
    c.decode(body)
    state = _read_shop_state(save)
    payload = c.field(1, 0)
    for sid in sorted(s for s in SHELVES if s != 9):
        wire = _encode_shop(state, sid, c, catalog)
        if wire is not None:
            payload += c.field(2, wire)
    return 202, payload, 0


def shopping_mall_list(save, body, c, catalog):
    """GetShoppingMallListReq (1652) -> GetShoppingMallListRsp (1653)."""
    c.decode(body)
    state = _read_shop_state(save)
    payload = c.field(1, 0)
    for sid in (9,):
        wire = _encode_shop(state, sid, c, catalog)
        if wire is not None:
            payload += c.field(2, wire)
    return 1653, payload, 0


def refresh_shop(save, body, c, catalog):
    """ManualRefreshShopReq (205) -> ManualRefreshShopRsp (206)."""
    try:
        req = c.decode(body)
    except ValueError:
        return 206, c.field(1, 1), 1
    sid_list = req.get(1)
    if not sid_list or len(sid_list) != 1 or not isinstance(sid_list[0], int):
        return 206, c.field(1, 1), 1
    sid = sid_list[0]
    if sid not in SHELVES:
        return 206, c.field(1, 1), 1
    with save.lock:
        state = deepcopy(save.reload())
        rt = _ensure_runtime(state)
        refreshes = int(rt["refresh_counts"].get(str(sid), 0))
        if refreshes >= MAX_MANUAL_REFRESH:
            return 206, c.field(1, 1), 1
        pages = _pages(state, sid, catalog)
        if len(pages) < 2:
            return 206, c.field(1, 1), 1
        page = (_page_index(state, sid, pages) + 1) % len(pages)
        rt["offsets"][str(sid)] = page * PAGE_SIZE
        rt["refresh_counts"][str(sid)] = refreshes + 1
        save.data = state
        save.commit()
    return 206, c.field(1, 0), 0


def buy_goods(save, body, c, catalog):
    """BuyGoodsReq (203) -> BuyGoodsRsp (204)."""
    try:
        req = c.decode(body)
    except ValueError:
        return 204, c.field(1, RET_FAIL), RET_FAIL

    for tag in (1, 2):
        vals = req.get(tag)
        if not vals or len(vals) != 1 or not isinstance(vals[0], int):
            return 204, c.field(1, RET_FAIL), RET_FAIL
    sid, gid = req[1][0], req[2][0]

    def fail(rc: int):
        return 204, c.field(1, rc) + c.field(2, sid) + c.field(3, gid), rc

    if any(len(req[tag]) != 1 or type(req[tag][0]) is not int for tag in (3, 4, 5) if tag in req):
        return fail(RET_COUPON_ERROR)
    coupon_id, coupon_num, mcoin_coupon_id = (req.get(tag, [0])[0] for tag in (3, 4, 5))

    row = GOODS.get(gid)
    if sid not in SHELVES or row is None:
        return fail(RET_GOODS_NOT_EXIST)

    with save.lock:
        state = deepcopy(save.reload())
        rt = _ensure_runtime(state)
        visible = _visible_goods_for_shelf(state, sid, catalog)
        if gid not in visible:
            return fail(RET_GOODS_NOT_EXIST)

        count = _buy_count(state, sid, gid)
        max_times = int(row.get("max_buy_times", 0))
        if max_times > 0 and count >= max_times:
            return fail(RET_BUY_TIMES_LACK)

        inv = _inventory(state)

        # Validate optional coupons
        if coupon_id > 0:
            need_c = max(1, coupon_num)
            if inv.get(coupon_id, {}).get("num", 0) < need_c:
                return fail(RET_COUPON_LACK)
        if mcoin_coupon_id > 0:
            if inv.get(mcoin_coupon_id, {}).get("num", 0) < 1:
                return fail(RET_COUPON_LACK)
        # No 2.9 reduction formula is available. Never consume a coupon at
        # full price or let its ID double as a second deduction of the cost.
        if coupon_id or coupon_num or mcoin_coupon_id:
            return fail(RET_COUPON_ERROR)

        # Compute effective price (ShopGoodsPriceRate + Discount)
        price = effective_price(row, count)
        main = state["main"]
        for key in ("hcoin", "scoin", "mcoin"):
            if int(main.get(key, 0)) < price[key]:
                return fail(RET_MONEY_LACK)
        costs = Counter()
        for cid, cnum in price["cost_items"]:
            costs[cid] += cnum
        for cid, cnum in costs.items():
            if inv.get(cid, {}).get("num", 0) < cnum:
                return fail(RET_MONEY_LACK)

        # Deduct currencies and aggregated cost items.
        for key in ("hcoin", "scoin", "mcoin"):
            if price[key]:
                main[key] = int(main.get(key, 0)) - price[key]
        for cid, cnum in costs.items():
            inv[cid]["num"] -= cnum

        # Grant target item
        try:
            _grant_single_item(state, row["kind"], row["item_id"], row["item_level"], row["item_num"])
        except ValueError as exc:
            msg = str(exc)
            if msg == "equipment_full":
                return fail(RET_EQUIPMENT_FULL)
            if msg in ("dress_owned", "medal_owned"):
                return fail(RET_BUY_TIMES_LACK)
            return fail(RET_FAIL)

        from modules29 import story_missions
        story_missions.record_event(state, 213, row["item_id"], row["item_num"])
        if sid == 1:
            story_missions.record_event(state, 337, 4)
        if price["hcoin"] or price["scoin"]:
            from modules29 import daily
            daily.record_action(state, 203)
        new_count = count + 1
        if row["kind"] in PERMANENT_KINDS or row.get("permanent"):
            rt["permanent_records"][str(gid)] = new_count
        else:
            rt["daily_records"][f"{sid}:{gid}"] = new_count

        presets_gm.replace_state(save, state)

        rsp = b"".join(
            c.field(t, v)
            for t, v in (
                (1, RET_SUCC),
                (2, sid),
                (3, gid),
                (4, new_count if max_times else 0),
                (5, row["item_id"]),
                (6, max(1, row["item_level"])),
                (7, row["item_num"]),
            )
        )
        return 204, rsp, RET_SUCC
