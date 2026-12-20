"""Complete Dormitory, Island, Cabin, Venture, GrandKey, and StorySweep handlers for 2.9."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import time
import secrets

from modules29 import home, resource_recovery, dispatch_jobs, daily
from modules29.missions_mail import grant_reward, grant_earned
from modules29.presets_gm import CATALOG as GROWTH, ROWS
from modules29.presets_gm import replace_state

DATA = home.DATA
GRANDKEY_CATALOG = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures" / "grandkey_catalog.json").read_text(encoding="utf8")
)

# Default 2.9 Island venture pool (deterministic offline seed)
DEFAULT_VENTURES = (
    {"id": 1001, "end_time": 0, "avatar_id": 0, "scoin": 2500},
    {"id": 1002, "end_time": 0, "avatar_id": 0, "scoin": 3200},
    {"id": 1003, "end_time": 0, "avatar_id": 0, "scoin": 4000},
    {"id": 1004, "end_time": 0, "avatar_id": 0, "scoin": 4800},
    {"id": 1005, "end_time": 0, "avatar_id": 0, "scoin": 5500},
    {"id": 1006, "end_time": 0, "avatar_id": 0, "scoin": 6500},
)

DEFAULT_GRAND_KEY_IDS = tuple(sorted(int(k) for k in GRANDKEY_CATALOG["keys"]))


def _scalar(req: dict, tag: int, default: int = 0) -> int:
    vals = req.get(tag)
    if not vals:
        return default
    if len(vals) != 1 or not isinstance(vals[0], int):
        raise ValueError(f"invalid scalar at tag {tag}")
    return vals[0]


_DORM_CATALOG_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "dorm_catalog.json"
DORM_CATALOG = json.loads(_DORM_CATALOG_PATH.read_text(encoding="utf-8"))
_DEFAULT_SURFACES = [[140015, 0, 0, 0, 0], [140013, 0, 0, 0, 0], [140016, 0, 0, 0, 0]]


def _houses_map(state: dict) -> dict[str, dict]:
    dorm = state.get("dormitory", {})
    houses = dorm.get("houses")
    if isinstance(houses, dict) and houses:
        return houses
    return {
        str(DATA["house_id"]): {
            "level": dorm.get("house_levels", {}).get(str(DATA["house_id"]), 1),
            "rooms": list(DATA["rooms"]),
        }
    }


def dorm_comfort(state):
    """Pool owned furniture once. Room effects cap the best pieces per type."""
    dorm = state.get("dormitory", {})
    layouts = dorm.get("room_furniture", {})
    owned = Counter({int(k): int(n) for k, n in dorm.get("depot", {}).items()})
    limits = Counter()
    for house_id, house in _houses_map(state).items():
        rooms = set(house.get("rooms", []))
        effects = []
        for rid in rooms:
            effects.extend(DORM_CATALOG["rooms"][str(rid)]["initial_limits"])
            owned.update(row[0] for row in layouts.get(str(rid), _DEFAULT_SURFACES))
        for lv in range(2, int(house.get("level", 1)) + 1):
            deco = DORM_CATALOG["decorations"].get(f"{house_id}:{lv}")
            if deco and deco["target_room"] in rooms:
                effects.extend(deco["effects"])
        for eid in effects:
            effect = DORM_CATALOG["effects"].get(str(eid))
            if effect and effect["type"] == 1:
                limits[effect["para"]] += effect["sub_para"]
    scores = []
    for ident, count in owned.items():
        row = DORM_CATALOG["furniture"].get(str(ident))
        if row and count > 0:
            scores.append((row["comfort"], row["edit_type"], count))
    total = 0
    for value, kind, count in sorted(scores, reverse=True):
        take = min(count, max(0, limits[kind]))
        total += take * value
        limits[kind] -= take
    return total


def _pay_furniture(state, row, num, *, unlock=False):
    scoin, hcoin, item, count = (
        ('scoin_unlock', 'hcoin_unlock', 'unlock_item_id', 'unlock_item_num') if unlock else
        ('scoin_cost', 'hcoin_cost', 'cost_item_id', 'cost_item_num')
    )
    return home.pay_cost(
        state, scoin=row[scoin] * num, hcoin=row[hcoin] * num,
        materials=((row[item], row[count] * num),),
    )


def _inventory_furniture(rows):
    counts = Counter(row[0] for row in rows)
    # Every room comes with these three built-in finishes. They are not depot stock.
    return counts - Counter(row[0] for row in _DEFAULT_SURFACES)


def _furniture_count(dorm, fid):
    placed = sum(_inventory_furniture(rows)[fid] for rows in dorm.get('room_furniture', {}).values())
    return int(dorm.get('depot', {}).get(str(fid), 0)) + placed


def _encode_house(state: dict, codec, house_id: int | None = None) -> bytes:
    dorm = state.get("dormitory", {})
    houses = _houses_map(state)
    hid = house_id if house_id is not None else DATA["house_id"]
    hmeta = houses.get(str(hid), {"level": 1, "rooms": list(DATA["rooms"])})
    furniture = dorm.get("room_furniture", {})
    residents = dorm.get("room_avatars", {})
    house_names = dorm.get("house_names", {})
    room_names = dorm.get("room_names", {})
    rooms_wire = []
    for room_id in hmeta.get("rooms", DATA["rooms"]):
        room = codec.field(1, room_id)
        rname = room_names.get(str(room_id))
        if isinstance(rname, str) and rname:
            room += codec.field(2, rname)
        rows = furniture[str(room_id)] if str(room_id) in furniture else _DEFAULT_SURFACES
        for row in rows:
            room += codec.field(
                3, b"".join(codec.field(tag, value) for tag, value in enumerate(row, 1))
            )
        for avatar in residents.get(str(room_id), []):
            room += codec.field(4, avatar)
        rooms_wire.append(codec.field(3, room))
    level = int(hmeta.get("level", 1))
    out = codec.field(1, hid)
    hname = house_names.get(str(hid))
    if isinstance(hname, str) and hname:
        out += codec.field(2, hname)
    return out + b"".join(rooms_wire) + codec.field(4, level)


# ---------------------------------------------------------------------------
# Dormitory (11 endpoints: 705, 709, 713, 721, 723, 725, 727, 729, 731, 735, 780)
# ---------------------------------------------------------------------------

def edit_dorm_room(save, body, codec, catalog):
    """EditDormRoomReq (705) -> EditDormRoomRsp (706)."""
    failure = 706, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        house_id = _scalar(req, 1)
        room_id = _scalar(req, 2)
        incoming = req.get(3, [])
        if set(req) - {1, 2, 3} or len(incoming) > 512 or any(not isinstance(raw, bytes) for raw in incoming):
            return failure
        rows = []
        for raw in incoming:
            rf = codec.decode(raw)
            row = [_scalar(rf, tag, 0) for tag in range(1, 6)]
            if set(rf) - {1, 2, 3, 4, 5} or not row[0]:
                return failure
            rows.append(row)
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        houses = _houses_map(state)
        hmeta = houses.get(str(house_id))
        if hmeta is None or room_id not in hmeta.get("rooms", []):
            return failure
        dorm = state.setdefault("dormitory", {})
        layouts = dict(dorm.get("room_furniture", {}))
        old_rows = layouts[str(room_id)] if str(room_id) in layouts else _DEFAULT_SURFACES
        old_counts = _inventory_furniture(old_rows)
        new_counts = _inventory_furniture(rows)
        if any(str(fid) not in DORM_CATALOG["furniture"] and count > old_counts[fid]
               for fid, count in new_counts.items()):
            return failure
        home.seed_dorm_starter(dorm)
        depot = dict(dorm.get("depot", {}))
        for fid in old_counts.keys() | new_counts.keys():
            key = str(fid)
            remaining = int(depot.get(key, 0)) + old_counts[fid] - new_counts[fid]
            if remaining < 0:
                return failure
            if remaining:
                depot[key] = remaining
            else:
                depot.pop(key, None)
        layouts[str(room_id)] = rows
        dorm["room_furniture"] = layouts
        dorm["depot"] = depot
        replace_state(save, state)
    return 706, codec.field(1, 0), 0


def unlock_dorm_house(save, body, codec, catalog):
    """UnlockDormHouseReq (709) -> UnlockDormHouseRsp (710)."""
    failure = 710, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        house_id = _scalar(req, 1)
        if not house_id:
            return failure
    except ValueError:
        return failure

    hcfg = DORM_CATALOG["houses"].get(str(house_id))
    if hcfg is None:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        houses = deepcopy(_houses_map(state))
        if str(house_id) in houses or state["main"]["level"] < hcfg["unlock_lv"]:
            return failure
        if hcfg["unlock_material"] and not home.pay_cost(state, materials=((hcfg["unlock_material"], 1),)):
            return failure
        rooms = list(hcfg["initial_rooms"])
        houses[str(house_id)] = {"level": 1, "rooms": rooms}
        dorm = state.setdefault("dormitory", {})
        dorm["houses"] = houses
        layouts = dorm.setdefault("room_furniture", {})
        for rid in rooms:
            layouts.setdefault(str(rid), [list(r) for r in _DEFAULT_SURFACES])
        replace_state(save, state)
        house_wire = _encode_house(state, codec, house_id)
    return 710, codec.field(1, 0) + codec.field(2, house_wire), 0


def level_up_dorm(save, body, codec, catalog):
    """LevelUpDormReq (713) -> LevelUpDormRsp (714)."""
    failure = 714, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        house_id = _scalar(req, 1, DATA["house_id"])
        target_level = _scalar(req, 2, 0)
    except ValueError:
        return failure

    now = int(time.time())
    with save.lock:
        state = deepcopy(save.reload())
        houses = deepcopy(_houses_map(state))
        hmeta = houses.get(str(house_id))
        if hmeta is None:
            return failure
        cur = int(hmeta.get("level", 1))
        nxt = cur + 1
        deco = DORM_CATALOG["decorations"].get(f"{house_id}:{nxt}")
        if (deco is None or target_level not in (0, nxt)
                or dorm_comfort(state) < deco["need_comfort"]
                or not home.pay_cost(state, materials=deco["materials"])):
            return failure
        effects_cfg = DORM_CATALOG["effects"]
        valid_rooms = set(DORM_CATALOG["houses"].get(str(house_id), {}).get("total_rooms", ()))
        layouts = state.setdefault("dormitory", {}).setdefault("room_furniture", {})
        for eid in deco["effects"]:
            eff = effects_cfg.get(str(eid))
            if eff and eff["type"] == 3:
                new_room = int(eff["para"])
                if new_room in valid_rooms and new_room not in hmeta["rooms"]:
                    hmeta["rooms"].append(new_room)
                    hmeta["rooms"].sort()
                    layouts.setdefault(str(new_room), [list(r) for r in _DEFAULT_SURFACES])
        hmeta["level"] = nxt
        dorm = state.setdefault("dormitory", {})
        dorm["houses"] = houses
        dorm.setdefault("house_levels", {})[str(house_id)] = nxt
        replace_state(save, state)
    return 714, codec.field(1, 0) + codec.field(2, house_id) + codec.field(3, now), 0


def buy_furniture(save, body, codec, catalog):
    """BuyFurnitureReq (721) -> BuyFurnitureRsp (722)."""
    failure = 722, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        items: list[tuple[int, int]] = []
        raw_tag1 = req.get(1, [])
        if raw_tag1 and all(isinstance(v, bytes) for v in raw_tag1):
            for raw in raw_tag1:
                sub = codec.decode(raw)
                fid = _scalar(sub, 1)
                num = _scalar(sub, 2, 1)
                if not fid or num <= 0 or num > 999:
                    return failure
                items.append((fid, num))
        else:
            fid = _scalar(req, 1)
            num = _scalar(req, 2, 1)
            if not fid or num <= 0 or num > 999:
                return failure
            items.append((fid, num))
    except ValueError:
        return failure

    furn_cfg = DORM_CATALOG.get("furniture", {})
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        home.seed_dorm_starter(dorm)
        depot = dorm["depot"]
        got = dorm["furniture_id_list"]
        unlocked = set(dorm["has_unlock_furniture_id_list"])
        for fid, num in items:
            row = furn_cfg.get(str(fid))
            cap = home.HOME_RULES["furniture_keep_limits"].get(str(fid), 0)
            if row is None:
                return failure
            if fid not in unlocked:
                return _home_error(722, codec, 2)
            if _furniture_count(dorm, fid) + num > (cap or 0xffffffff):
                return _home_error(722, codec, 6)
            if state["main"].get("hcoin", 0) < row["hcoin_cost"] * num:
                return _home_error(722, codec, 3)
            if state["main"]["scoin"] < row["scoin_cost"] * num:
                return _home_error(722, codec, 4)
            if not _pay_furniture(state, row, num):
                return _home_error(722, codec, 5)
            depot[str(fid)] = int(depot.get(str(fid), 0)) + num
            if fid not in got:
                got.append(fid)
        replace_state(save, state)
    return 722, codec.field(1, 0), 0


def _facility_row(dorm, kind):
    level = int(dorm.get("facility_levels", {}).get(str(kind), 1))
    return DORM_CATALOG["facilities"].get(f"{kind}:{level}")


def level_up_dorm_facility(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind, target = _scalar(req, 1), _scalar(req, 2)
        if set(req) - {1, 2} or kind not in DATA["facility_types"]:
            return _home_error(724, codec, 3)
    except ValueError:
        return _home_error(724, codec)

    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        key = str(kind)
        levels = dorm.get("facility_levels", {})
        target_level = int(levels.get(key, 1)) + 1
        table_key = f"{kind}:{target_level}"
        cfg = DORM_CATALOG["facilities"].get(table_key)
        if cfg is None or target not in (0, target_level):
            return _home_error(724, codec, 4)
        if key in dorm.get("facility_work", {}):
            return _home_error(724, codec, 2)
        if dorm.get("facility_upgrade"):
            return _home_error(724, codec, 7)
        if cfg["pre_type"] and int(levels.get(str(cfg["pre_type"]), 1)) < cfg["pre_level"]:
            return _home_error(724, codec, 5)
        if not home.pay_cost(state, materials=home.HOME_RULES["facility_materials"].get(table_key, ())):
            return _home_error(724, codec, 6)
        now = int(time.time())
        dorm["facility_upgrade"] = {"type": kind, "target_level": target_level, "end_time": now + cfg["upgrade_time"]}
        replace_state(save, state)
    return 724, codec.field(1, 0), 0


def finish_level_up_dorm_facility(save, body, codec, catalog):
    try:
        if codec.decode(body):
            return _home_error(726, codec)
    except ValueError:
        return _home_error(726, codec)
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        upgrade = dorm.get("facility_upgrade")
        if not isinstance(upgrade, dict) or not upgrade.get("type"):
            return _home_error(726, codec, 2)
        if int(time.time()) < int(upgrade.get("end_time", 0)):
            return _home_error(726, codec, 3)
        kind = upgrade["type"]
        levels = dorm.setdefault("facility_levels", {})
        target_level = int(upgrade.get("target_level", int(levels.get(str(kind), 1)) + 1))
        if f"{kind}:{target_level}" not in DORM_CATALOG["facilities"]:
            return _home_error(726, codec)
        levels[str(kind)] = target_level
        del dorm["facility_upgrade"]
        replace_state(save, state)
    return 726, codec.field(1, 0), 0


def _training_target(state, kind, ident):
    if kind in (1, 2):
        return next((a for a in state["avatars"] if a["id"] == ident and a.get("star")), None)
    if kind in (3, 4):
        items = state["weapons"] if kind == 3 else state["stigmata"]
        return next((item for item in items if item["unique_id"] == ident), None)


def _work_ready(now, active, cfg):
    return now >= int(active["begin_time"]) + int(cfg["op_time"])


def _cancel_training(dorm, key, now):
    power, next_at, limit = home.dorm_power(dorm, now)
    # Old jobs without a receipt may have paid less than the catalog price.
    paid = dorm["facility_work"].pop(key).get("energy_spent", 0)
    dorm["power"] = min(limit, power + (paid if type(paid) is int and paid > 0 else 0))
    if dorm["power"] < limit and next_at:
        dorm["power_recover_time"] = next_at
    else:
        dorm.pop("power_recover_time", None)


def recover_training(state, now):
    """Release stranded jobs before a later grant can reuse the missing UID."""
    dorm = state.get("dormitory", {})
    changed = False
    for kind in (1, 2, 3, 4):
        key = str(kind)
        job = dorm.get("facility_work", {}).get(key)
        if job and _training_target(state, kind, job.get("id")) is None:
            _cancel_training(dorm, key, now)
            changed = True
    return changed


def start_dorm_facility(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        raw_tag1 = req.get(1, [])
        if raw_tag1 and all(isinstance(v, bytes) for v in raw_tag1):
            if set(req) != {1}:
                return _home_error(728, codec)
            requests = [codec.decode(raw) for raw in raw_tag1]
            jobs = [(_scalar(sub, 1), _scalar(sub, 3)) for sub in requests]
        else:
            if set(req) - {1, 2}:
                return _home_error(728, codec)
            jobs = [(_scalar(req, 1), _scalar(req, 2))]
        kinds = {kind for kind, _ in jobs}
        if len(kinds) != len(jobs) or not kinds <= set(DATA["facility_types"]):
            return _home_error(728, codec, 2)
    except ValueError:
        return _home_error(728, codec)

    now = int(time.time())
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        work = dorm.setdefault("facility_work", {})
        power, next_recovery, limit = home.dorm_power(dorm, now)
        upgrade = dorm.get("facility_upgrade", {})
        for kind, ident in jobs:
            key = str(kind)
            cfg = _facility_row(dorm, kind)
            if cfg is None or not cfg["op_time"] or kind not in (1, 2, 3, 4, 9):
                return _home_error(728, codec, 6)
            if key in work:
                return _home_error(728, codec, 3)
            if upgrade.get("type") == kind:
                return _home_error(728, codec, 4)
            if cfg["pre_type"] and int(dorm.get("facility_levels", {}).get(str(cfg["pre_type"]), 1)) < cfg["pre_level"]:
                return _home_error(728, codec, 6)
            target = _training_target(state, kind, ident)
            if (kind == 9 and ident) or (kind != 9 and target is None):
                return _home_error(728, codec, 5)
            if kind in (1, 2) and any(
                work.get(str(other), {}).get("id") == ident for other in (1, 2)
            ):
                return _home_error(728, codec, 8)
            if kind == 2 and target.get("dorm_skill_point", 0) >= 50:
                return _home_error(728, codec, 5)
            if kind == 1:
                cap = next(r["avatarLevelLimit"] for r in GROWTH["PlayerLevelData"]
                           if r["level"] == state["main"]["level"])
                max_exp = next(r["exp"] for r in GROWTH["AvatarLevelData"] if r["level"] == cap)
                if target["level"] >= cap and target.get("exp", 0) >= max_exp:
                    return _home_error(728, codec, 5)
            if kind in (3, 4):
                meta = ROWS["WeaponData" if kind == 3 else "StigmataData"][target["id"]]
                if target["level"] >= meta["maxLv"]:
                    return _home_error(728, codec, 9 if kind == 3 else 10)
            if power < cfg["op_energy"]:
                return _home_error(728, codec, 7)
            power -= cfg["op_energy"]
            work[key] = {"id": ident, "begin_time": now, "energy_spent": cfg["op_energy"]}
        dorm["power"] = power
        if power < limit:
            dorm["power_recover_time"] = next_recovery or now + home.POWER_INTERVAL
        else:
            dorm.pop("power_recover_time", None)
        replace_state(save, state)
    return 728, codec.field(1, 0), 0


def _finish_training(state, kind, target, reward, codec, catalog):
    if kind in (1, 2):
        from modules29 import story_missions
        story_missions.record_event(state, 342, kind)
    if kind == 1:
        from modules29.battle_stage import _add_exp
        cap = next(row["avatarLevelLimit"] for row in GROWTH["PlayerLevelData"]
                   if row["level"] == state["main"]["level"])
        _add_exp(target, reward, GROWTH["AvatarLevelData"], cap)
    elif kind == 2:
        current = int(target.get("dorm_skill_point", 0))
        target["dorm_skill_point"] = max(current, min(50, current + reward))
    elif kind in (3, 4):
        meta = ROWS["WeaponData" if kind == 3 else "StigmataData"][target["id"]]
        levels = {row["level"]: row["Type1"][meta["expType"]] for row in GROWTH["EquipmentLevelData"]}
        level, exp = target["level"], int(target.get("exp", 0)) + reward
        while level < meta["maxLv"] and exp >= levels[level]:
            exp -= levels[level]
            level += 1
        target.update(level=level, exp=min(exp, levels[level]) if level == meta["maxLv"] else exp)
    elif kind == 9:
        grant_reward(state, {"stamina": reward}, catalog, codec)


def finish_dorm_facility(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind, finish_all = _scalar(req, 1), _scalar(req, 2)
        if set(req) - {1, 2} or finish_all not in (0, 1):
            return _home_error(730, codec)
        if not finish_all and kind not in DATA["facility_types"]:
            return _home_error(730, codec, 2)
    except ValueError:
        return _home_error(730, codec)

    finished = []
    now = int(time.time())
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        work = dorm.get("facility_work", {})
        targets = [int(key) for key in work] if finish_all else [kind]
        if not targets or (not finish_all and str(kind) not in work):
            return _home_error(730, codec, 3)
        for fk in targets:
            key = str(fk)
            active, cfg = work[key], _facility_row(dorm, fk)
            if cfg is None or not cfg["op_time"] or fk not in (1, 2, 3, 4, 9):
                continue
            target = _training_target(state, fk, int(active["id"]))
            if not _work_ready(now, active, cfg) or (fk != 9 and target is None):
                continue
            try:
                _finish_training(state, fk, target, cfg["op_reward"], codec, catalog)
            except ValueError:
                return _home_error(730, codec)
            del work[key]
            finished.append(codec.field(3, codec.field(1, fk) + codec.field(2, cfg["level"])
                                        + codec.field(3, 0) + codec.field(4, 0)))
        if not finished:
            return _home_error(730, codec, 4)
        replace_state(save, state)
    return 730, codec.field(1, 0) + b"".join(finished), 0


def disjoin_furniture(save, body, codec, catalog):
    """DisjoinFurnitureReq (1629) -> DisjoinFurnitureRsp (1630)."""
    failure = 1630, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        raw_items = req.get(1, [])
        if not raw_items or any(not isinstance(v, bytes) for v in raw_items):
            return failure
        items: list[tuple[int, int]] = []
        for raw in raw_items:
            sub = codec.decode(raw)
            fid = _scalar(sub, 1)
            num = _scalar(sub, 2, 1)
            if not fid or num <= 0 or num > 999:
                return failure
            items.append((fid, num))
    except ValueError:
        return failure

    furn_cfg = DORM_CATALOG["furniture"]
    needed = Counter()
    for fid, num in items:
        needed[fid] += num
    gained = Counter()
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        home.seed_dorm_starter(dorm)
        depot = dorm["depot"]
        for fid, num in needed.items():
            row = furn_cfg.get(str(fid))
            if not row or not row["delete_materials"]:
                return failure
            remaining = int(depot.get(str(fid), 0)) - num
            if remaining < 0:
                return 1630, codec.field(1, 2), 2
            if remaining:
                depot[str(fid)] = remaining
            else:
                del depot[str(fid)]
            for mid, count in row["delete_materials"]:
                gained[int(mid)] += int(count) * num
        try:
            grant_reward(state, {"items": [
                {"kind": "material", "id": mid, "count": count}
                for mid, count in gained.items()
            ]}, {"records": GROWTH}, codec)
        except ValueError:
            return failure
        replace_state(save, state)
    mats_wire = b"".join(
        codec.field(2, codec.field(1, mid) + codec.field(2, mnum))
        for mid, mnum in sorted(gained.items())
    )
    return 1630, codec.field(1, 0) + mats_wire, 0


def cancel_dorm_facility(save, body, codec, catalog):
    """CancelDormFacilityReq (731) -> CancelDormFacilityRsp (732)."""
    failure = 732, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        kind = _scalar(req, 1)
        if kind not in DATA["facility_types"]:
            return failure
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.get("dormitory", {})
        work = dorm.get("facility_work", {})
        active = work.get(str(kind))
        if active is None:
            return _home_error(732, codec, 2)
        cfg = _facility_row(dorm, kind)
        now = int(time.time())
        missing = kind in (1, 2, 3, 4) and _training_target(state, kind, active.get("id")) is None
        if not missing and cfg and cfg["op_time"] and _work_ready(now, active, cfg):
            return _home_error(732, codec, 3)
        _cancel_training(dorm, str(kind), now)
        replace_state(save, state)
    return 732, codec.field(1, 0), 0


def set_dorm_sns_info(save, body, codec, catalog):
    """SetDormSnsInfoReq (735) -> SetDormSnsInfoRsp (736)."""
    failure = 736, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        if not req or any(tag not in (1, 2, 3, 4) for tag in req):
            return failure
        updates = {}
        for tag, key in ((1, "show_house"), (2, "show_room"), (3, "visit_avatar"), (4, "is_allow_visit")):
            if tag in req:
                updates[key] = _scalar(req, tag)
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        display = dorm.setdefault("display", {"show_house": DATA["house_id"], "show_room": DATA["rooms"][0]})
        display.update(updates)
        replace_state(save, state)
    return 736, codec.field(1, 0), 0


def unlock_furniture(save, body, codec, catalog):
    """UnlockFurnitureReq (780) -> UnlockFurnitureRsp (781)."""
    failure = 781, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        fid = _scalar(req, 1)
        if not fid:
            return failure
    except ValueError:
        return failure

    row = DORM_CATALOG["furniture"].get(str(fid))
    if row is None:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        home.seed_dorm_starter(dorm)
        unlocked = dorm["has_unlock_furniture_id_list"]
        if fid in unlocked:
            return _home_error(781, codec, 3)
        if not (row["scoin_unlock"] or row["hcoin_unlock"] or row["unlock_item_num"]):
            return _home_error(781, codec, 2)
        cap = home.HOME_RULES["furniture_keep_limits"].get(str(fid), 0)
        if row["unlock_add"] and _furniture_count(dorm, fid) + row["unlock_add"] > (cap or 0xffffffff):
            return _home_error(781, codec, 2)
        if state["main"].get("hcoin", 0) < row["hcoin_unlock"]:
            return _home_error(781, codec, 4)
        if state["main"]["scoin"] < row["scoin_unlock"]:
            return _home_error(781, codec, 5)
        if not _pay_furniture(state, row, 1, unlock=True):
            return _home_error(781, codec, 6)
        if row["unlock_add"]:
            depot = dorm["depot"]
            depot[str(fid)] = int(depot.get(str(fid), 0)) + row["unlock_add"]
            if fid not in dorm["furniture_id_list"]:
                dorm["furniture_id_list"].append(fid)
        unlocked.append(fid)
        replace_state(save, state)
    return 781, codec.field(1, 0), 0


# ---------------------------------------------------------------------------
# Island Cabins (160, 162, 164, 166, 358)
# ---------------------------------------------------------------------------

def _home_error(command, codec, code=1):
    return command, codec.field(1, code), code


def extend_cabin(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind = _scalar(req, 1)
        if set(req) != {1} or kind not in DATA["cabin_types"]:
            return _home_error(161, codec)
    except ValueError:
        return _home_error(161, codec)

    with save.lock:
        state = deepcopy(save.reload())
        island = state.setdefault("island", {})
        grades = island.setdefault("cabin_extends", {})
        key = str(kind)
        grade = int(grades.get(key, 1))
        current = home.HOME_RULES["extend_grades"].get(f"{key}:{grade}")
        upgrade = home.HOME_RULES["extend_grades"].get(f"{key}:{grade + 1}")
        if current is None or upgrade is None:
            return _home_error(161, codec)
        level = int(island.get("cabin_levels", {}).get(key, 1))
        if level < current["max_level"]:
            return _home_error(161, codec, 5)
        if state["main"]["scoin"] < upgrade["scoin"]:
            return _home_error(161, codec, 3)
        if not home.pay_cost(state, scoin=upgrade["scoin"], materials=upgrade["materials"]):
            return _home_error(161, codec, 4)
        grades[key] = grade + 1
        replace_state(save, state)
    return 161, codec.field(1, 0), 0


def cabin_finish_price(seconds):
    # JP IslandModule.GetFinishLevelUpNowHcoinCost: CabinTimePrice
    # brackets are incremental. Only the final sum is rounded up.
    total = 0
    for start, end, price in ((1, 60, 1), (61, 3600, 12), (3601, 86400, 162),
                              (86401, 604800, 497), (604801, 2419200, 1740)):
        if seconds < start:
            break
        size = end - start + 1
        elapsed = min(end, seconds) - start + 1
        total += (price * elapsed + size - 1) // size
    return total


def finish_cabin_level_up(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind = _scalar(req, 1)
        if set(req) != {1} or kind not in DATA["cabin_types"]:
            return _home_error(163, codec)
    except ValueError:
        return _home_error(163, codec)

    with save.lock:
        state = deepcopy(save.reload())
        island = state.setdefault("island", {})
        upgrades = island.get("cabin_upgrades", {})
        levels = island.setdefault("cabin_levels", {})
        key = str(kind)
        now = int(time.time())
        deadline = int(upgrades.get(key, 0))
        next_level = int(levels.get(key, 1)) + 1
        if deadline <= 0 or f"{key}:{next_level}" not in DORM_CATALOG["cabin_levels"]:
            return _home_error(163, codec)
        price = cabin_finish_price(deadline - now)
        if price and not home.pay_cost(state, hcoin=price):
            return _home_error(163, codec, 2)
        if key == home.COLLECT_CABIN:
            home.settle_collect_progress(state, min(deadline, now))
        del upgrades[key]
        levels[key] = next_level
        replace_state(save, state)
    return 163, codec.field(1, 0), 0


def speed_up_island_cabin(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        material, quantity = _scalar(req, 1), _scalar(req, 2)
        speedup = home.HOME_RULES["speedups"].get(str(material))
        if set(req) != {1, 2} or not speedup or not 1 <= quantity <= 999:
            return _home_error(359, codec)
    except ValueError:
        return _home_error(359, codec)

    with save.lock:
        state = deepcopy(save.reload())
        island = state.get("island", {})
        upgrades = island.get("cabin_upgrades", {})
        now = int(time.time())
        active = [key for key, deadline in upgrades.items() if int(deadline) > now]
        # The JP request contains no cabin selector. Do not charge when there are multiple candidates.
        if len(active) != 1:
            return _home_error(359, codec)
        key = active[0]
        remaining = int(upgrades[key]) - now
        if speedup["percent"]:
            if quantity != 1:
                return _home_error(359, codec)
            level = int(island.get("cabin_levels", {}).get(key, 1)) + 1
            row = DORM_CATALOG["cabin_levels"].get(f"{key}:{level}")
            if row is None:
                return _home_error(359, codec)
            seconds = row["duration"] * speedup["percent"] // 100
        else:
            seconds = speedup["seconds"]
            if (quantity - 1) * seconds >= remaining:
                return _home_error(359, codec)
        if not home.pay_cost(state, materials=((material, quantity),)):
            return _home_error(359, codec, 2)
        upgrades[key] = max(now, int(upgrades[key]) - seconds * quantity)
        replace_state(save, state)
    return 359, codec.field(1, 0), 0


def _island_power_limit(state):
    island = state.get("island", {})
    level = int(island.get("cabin_levels", {}).get("1", 1))
    limits = home.HOME_RULES["power_limits"]
    base = limits[str(max(1, min(level, len(limits))))]
    comfort = dorm_comfort(state)
    bonus = max((power for threshold, power in home.HOME_RULES["comfort_power"] if threshold <= comfort), default=0)
    facility_level = state.get("dormitory", {}).get("facility_levels", {}).get("7", 1)
    return base + bonus + home.HOME_RULES["facility_power"].get(str(facility_level), 0)


def add_cabin_tech(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind = _scalar(req, 1)
        pos_x = resource_recovery.signed_coordinate(_scalar(req, 2))
        pos_y = resource_recovery.signed_coordinate(_scalar(req, 3))
        if set(req) != {1, 2, 3}:
            return _home_error(165, codec)
        if kind not in DATA["cabin_types"]:
            return _home_error(165, codec, 2)
        node = home.CABIN_TECH_NODES.get((kind, pos_x, pos_y))
        if node is None:
            return _home_error(165, codec)
    except ValueError:
        return _home_error(165, codec)

    with save.lock:
        state = deepcopy(save.reload())
        island = state.setdefault("island", {})
        key = str(kind)
        nodes = home.cabin_tech_nodes(state, kind)
        if (pos_x, pos_y) in nodes:
            return 165, codec.field(1, 0), 0
        if int(island.get("cabin_levels", {}).get(key, 1)) < node["UnlockLevel"]:
            return _home_error(165, codec, 5)
        if node["UnlockAvatarID"] and not any(
            a["id"] == node["UnlockAvatarID"] and a.get("star") and a["level"] >= node["UnlockAvatarLevel"]
            for a in state["avatars"]
        ):
            return _home_error(165, codec, 7)
        if (pos_x, pos_y) != (0, 0) and not any(
            abs(pos_x - x) + abs(pos_y - y) == 1 for x, y in nodes
        ):
            return _home_error(165, codec, 4)
        power = sum(
            tech["PowerCost"] for cabin in DATA["cabin_types"]
            for tech in home.cabin_tech_nodes(state, cabin).values()
        )
        if power + node["PowerCost"] > _island_power_limit(state):
            return _home_error(165, codec, 6)
        if key == home.COLLECT_CABIN:
            home.settle_collect_progress(state, int(time.time()))
        entries = island.setdefault("cabin_techs", {}).setdefault(key, [])
        entries.append({"pos_x": pos_x, "pos_y": pos_y})
        replace_state(save, state)
    return 165, codec.field(1, 0), 0


def reset_cabin_tech(save, body, codec, catalog):
    try:
        req = codec.decode(body)
        kind = _scalar(req, 1)
        if set(req) != {1} or kind not in DATA["cabin_types"]:
            return _home_error(167, codec, 3)
    except ValueError:
        return _home_error(167, codec)

    with save.lock:
        state = deepcopy(save.reload())
        island = state.setdefault("island", {})
        techs = island.get("cabin_techs", {})
        key = str(kind)
        active = home.cabin_tech_nodes(state, kind)
        if not active:
            return _home_error(167, codec)
        if kind == 5 and any(v.get("end_time", 0) for v in island.get("ventures", ())):
            return _home_error(167, codec, 4)
        cost = sum(node["ResetSCoin"] for node in active.values())
        if not home.pay_cost(state, scoin=cost):
            return _home_error(167, codec, 2)
        if key == home.COLLECT_CABIN:
            home.settle_collect_progress(state, int(time.time()))
        # Only the visible nodes shown in the reset quote are being reset.
        techs[key] = [t for t in techs[key] if home.cabin_position(t) not in active]
        replace_state(save, state)
    return 167, codec.field(1, 0), 0


# ---------------------------------------------------------------------------
# Island Ventures (168, 171, 173, 175, 177, 209, 221) & Island Events (241, 243)
# ---------------------------------------------------------------------------

def _venture_pool() -> list[dict]:
    rows = DORM_CATALOG.get("ventures")
    if isinstance(rows, list) and rows:
        return rows
    return [dict(v) for v in DEFAULT_VENTURES]


VENTURE_CABIN = json.loads(
    (Path(__file__).resolve().parents[1] / "fixtures/venture_cabin61.json").read_bytes()
)


def _venture_rules(state):
    base = VENTURE_CABIN["base"]
    level = int(state.get("island", {}).get("cabin_levels", {}).get("5", 1))
    level = min(max(1, level), len(base))
    slots, parallel, _ = base[str(level)]
    unlocked = {tuple(pair) for i in range(1, level + 1) for pair in base[str(i)][2]}
    for (x, y), node in home.cabin_tech_nodes(state, 5).items():
        if node["UnlockLevel"] > level:
            continue
        if node["AbilityType"] == 2:
            slots += node["Argument1"]
        elif node["AbilityType"] == 3:
            parallel += node["Argument1"]
        elif node["AbilityType"] == 4:
            unlocked.add(tuple(VENTURE_CABIN["unlock"][f"{x}:{y}"]))
    captain = state["main"]["level"]
    if captain >= 80 and level == len(base):
        unlocked |= {(80, diff) for lv, diff in unlocked if lv == 70}
    pool = [int(key) for key, spec in dispatch_jobs.VENTURES["jobs"].items()
            if spec["level"] <= max(10, captain)
            and (spec["level"], VENTURE_CABIN["difficulty"][key]) in unlocked]
    return slots, parallel, pool


def _ensure_ventures(state, *, refresh=False):
    isl = state.setdefault("island", {})
    slots, _, pool = _venture_rules(state)
    day = daily.business_date().isoformat()
    expired = isl.get("venture_day", day) < day
    if expired:
        isl["venture_refresh_times"] = 0
    isl["venture_day"] = max(day, isl.get("venture_day", day))
    rows = [r for r in isl.get("ventures") or [] if isinstance(r, dict)
            and str(r.get("id")) in dispatch_jobs.VENTURES["jobs"]]
    # Never evict an active or unclaimed job when the cabin loses technology.
    kept = {r["id"]: r for r in rows if r.get("end_time")}
    if not (refresh or expired):
        for row in rows:
            if len(kept) >= slots:
                break
            if row["id"] in pool:
                kept.setdefault(row["id"], row)
    old = {r["id"] for r in rows}
    cursor = int(isl.get("venture_cursor", 0)) % len(pool)
    rotated = pool[cursor:] + pool[:cursor]
    for vid in sorted(rotated, key=old.__contains__):
        if len(kept) >= slots:
            break
        if vid in kept:
            continue
        kept[vid] = dict(id=vid, end_time=0, avatar_id=0, avatar_ids=[])
        cursor = (pool.index(vid) + 1) % len(pool)
    isl["venture_cursor"] = cursor
    isl["ventures"] = list(kept.values())
    return isl["ventures"]


def _encode_venture(v: dict, codec) -> bytes:
    payload = codec.field(1, int(v["id"]))
    if v.get("end_time"):
        payload += codec.field(2, int(v["end_time"]))
    avatars = v.get("avatar_ids") or ([v["avatar_id"]] if v.get("avatar_id") else [])
    for aid in avatars:
        payload += codec.field(3, int(aid))
    return payload


def get_island_venture(save, body, codec, catalog):
    """GetIslandVentureReq (168) -> GetIslandVentureRsp (169)."""
    with save.lock:
        state = deepcopy(save.reload())
        before = deepcopy(state.get("island", {}))
        ventures = _ensure_ventures(state)
        if state["island"] != before:
            replace_state(save, state)
        refresh_times = int(state.get("island", {}).get("venture_refresh_times", 0))
    reply = codec.field(1, 0)
    for v in ventures:
        reply += codec.field(2, _encode_venture(v, codec))
    reply += codec.field(3, 1) + codec.field(4, refresh_times)
    return 169, reply, 0


def refresh_island_venture(save, body, codec, catalog):
    """RefreshIslandVentureReq (171) -> RefreshIslandVentureRsp (172)."""
    with save.lock:
        state = deepcopy(save.reload())
        isl = state.setdefault("island", {})
        _ensure_ventures(state, refresh=True)
        isl["venture_refresh_times"] = int(isl.get("venture_refresh_times", 0)) + 1
        replace_state(save, state)
    return 172, codec.field(1, 0), 0


def dispatch_island_venture(save, body, codec, catalog):
    """DispatchIslandVentureReq (173) -> DispatchIslandVentureRsp (174)."""
    failure = 174, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        vid = _scalar(req, 1)
        aids = codec.numeric_list(req, 2)
        if not vid or not aids:
            return failure
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        ventures = _ensure_ventures(state)
        if sum(bool(v.get("end_time")) for v in ventures) >= _venture_rules(state)[1]:
            return failure
        target = next((v for v in ventures if v["id"] == vid), None)
        spec = dispatch_jobs.VENTURES["jobs"].get(str(vid))
        if not target or target.get("end_time") or not spec:
            return failure
        if state["main"]["level"] < spec["level"] or state["main"]["stamina"] < spec["cost"]:
            return failure
        if not dispatch_jobs.eligible(dispatch_jobs.team(state, aids), spec):
            return failure
        state["main"]["stamina"] -= spec["cost"]
        # The JP client lists possible drops, but lacks server group weights.
        target.update(avatar_ids=list(aids), avatar_id=aids[0], charged=spec["cost"],
                      end_time=int(time.time()) + dispatch_jobs.duration(state, spec["seconds"]),
                      scoin=spec["coin"], exp=spec["exp"], drop=secrets.choice(spec["pool"]))
        replace_state(save, state)
    return 174, codec.field(1, 0), 0


def _release_venture(row):
    row.update(end_time=0, avatar_id=0, avatar_ids=[])
    for key in ("charged", "exp", "drop", "duty_done"):
        row.pop(key, None)


def get_island_venture_reward(save, body, codec, catalog):
    from modules29 import story_missions, battle_stage
    failure = 176, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        vid, take_all = _scalar(req, 1), _scalar(req, 2)
        if take_all not in (0, 1) or not (vid or take_all):
            return failure
    except ValueError:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        now = int(time.time())
        ready = [v for v in _ensure_ventures(state) if (take_all or v["id"] == vid)
                 and 0 < v.get("end_time", 0) <= now and (v.get("avatar_ids") or v.get("avatar_id"))]
        if not ready:
            return failure
        daily.runtime(state, now)
        reply = bytearray(codec.field(1, 0))
        drops = []
        for v in ready:
            reward = {"scoin": v.get("scoin", 2500)}
            if v.get("exp"):
                reward["exp"] = v["exp"]
            reply.extend(codec.field(2, grant_earned(state, reward, catalog, codec)))
            if v.get("drop"):
                drops.append(dict(item_id=v["drop"], level=1, num=1))
            story_missions.record_event(state, 53)
            _release_venture(v)
        battle_stage._credit_drops(state, drops, catalog, codec)
        for d in drops:
            reply.extend(codec.field(3, battle_stage._encode_drop_item(d, codec)))
        replace_state(save, state)
    return 176, bytes(reply) + codec.field(4, 1) + codec.field(5, take_all), 0


def cancel_dispatch_island_venture(save, body, codec, catalog):
    failure = 178, codec.field(1, 1), 1
    try:
        vid = _scalar(codec.decode(body), 1)
    except ValueError:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        target = next((v for v in _ensure_ventures(state) if v["id"] == vid), None)
        if not target or target.get("end_time", 0) <= int(time.time()):
            return failure
        refund = target.get("charged", 0)
        state["main"]["stamina"] += refund
        _release_venture(target)
        replace_state(save, state)
    return 178, codec.field(1, 0) + codec.field(2, refund), 0


def speed_up_island_venture(save, body, codec, catalog):
    failure = 210, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        mid, count, vid = (_scalar(req, tag) for tag in (1, 2, 3))
    except ValueError:
        return failure
    seconds = dispatch_jobs.VENTURES["speed"].get(str(mid))
    if not seconds or count <= 0:
        return failure
    with save.lock:
        state = deepcopy(save.reload())
        target = next((v for v in _ensure_ventures(state) if v["id"] == vid), None)
        now = int(time.time())
        if not target or target.get("end_time", 0) <= now + (count - 1) * seconds:
            return failure
        item = next((m for m in state["materials"] if m["id"] == mid), None)
        if not item or item["num"] < count:
            return failure
        item["num"] -= count
        target["end_time"] = max(now, target["end_time"] - seconds * count)
        daily.runtime(state, now)
        replace_state(save, state)
    return 210, codec.field(1, 0), 0


def get_refresh_island_venture_info(save, body, codec, catalog):
    """GetRefreshIslandVentureInfoReq (221) -> GetRefreshIslandVentureInfoRsp (222)."""
    # Tag 2 is _refresh_price (hcoin cost; 0 = free offline refresh)
    return 222, codec.field(1, 0) + codec.field(2, 0), 0


def get_island_event(save, body, codec, catalog):
    """GetIslandEventReq (241) -> GetIslandEventRsp (242)."""
    return 242, codec.field(1, 0), 0


def finish_island_event(save, body, codec, catalog):
    """FinishIslandEventReq (243) -> FinishIslandEventRsp (244)."""
    # No active events are published by 241.
    return 244, codec.field(1, 1), 1


# ---------------------------------------------------------------------------
# Additional Dormitory Entry & Interaction Handlers
# (715, 717, 737, 741, 1109, 1111, 1631, 1633)
# ---------------------------------------------------------------------------

def set_dorm_name(save, body, codec, catalog):
    """SetDormNameReq (715) -> SetDormNameRsp (716)."""
    failure = 716, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        house_id = _scalar(req, 1, DATA["house_id"])
        room_id = _scalar(req, 2, 0)
        raw_name = req.get(3, [b""])[0]
        if not isinstance(raw_name, bytes):
            return failure
        new_name = raw_name.decode("utf-8", errors="replace").strip()
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        dorm = state.setdefault("dormitory", {})
        if room_id:
            dorm.setdefault("room_names", {})[str(room_id)] = new_name
        else:
            dorm.setdefault("house_names", {})[str(house_id)] = new_name
        replace_state(save, state)
    return 716, codec.field(1, 0), 0


def finish_dorm_event(save, body, codec, catalog):
    from modules29 import dorm_events
    return dorm_events.finish_event(save, body, codec, catalog)


def get_dorm_sns_data(save, body, codec, catalog):
    """GetDormSnsDataReq (737) -> GetDormSnsDataRsp (738)."""
    dorm = save.reload().get("dormitory", {})
    be_liked = int(dorm.get("be_liked_num", 0))
    be_visit = int(dorm.get("be_visit_num", 0))
    reply = codec.field(1, 0) + codec.field(2, be_liked) + codec.field(4, be_visit)
    return 738, reply, 0


def finish_dorm_talk(save, body, codec, catalog):
    from modules29 import dorm_events
    return dorm_events.finish_talk(save, body, codec, catalog)


def take_dorm_likes_drop(save, body, codec, catalog):
    """TakeDormLikesDropReq (1109) -> TakeDormLikesDropRsp (1110)."""
    return 1110, codec.field(1, 3) + codec.field(3, 0), 3  # NO_DROP, consistent with 1111


def check_dorm_likes_drop(save, body, codec, catalog):
    """CheckDormLikesDropReq (1111) -> CheckDormLikesDropRsp (1112)."""
    return 1112, codec.field(1, 0) + codec.field(2, 0) + codec.field(3, 0), 0


def take_dorm_daily_stamina(save, body, codec, catalog):
    from modules29.dorm_food import take

    return take(save, body, codec, catalog)


def get_dorm_vote_data(save, body, codec, catalog):
    """GetDormVoteDataReq (1633) -> GetDormVoteDataRsp (1634)."""
    return 1634, codec.field(1, 0) + codec.field(2, 0) + codec.field(3, 0) + codec.field(4, 0), 0


# ---------------------------------------------------------------------------
# GrandKey / Divine Keys (606, 853, 855, 857, 859, 861)
# ---------------------------------------------------------------------------

def _key_forms(state, kid):
    """Only actual key forms count. An untuned weapon is still an ordinary weapon."""
    forms = {}
    w2m = GRANDKEY_CATALOG["weapon_to_main"]
    target_mains = GRANDKEY_CATALOG["keys"][str(kid)]["main_weapon_ids"]
    for w in state.get("weapons", []):
        main_id = w2m.get(str(w["id"]))
        if main_id in target_mains:
            forms[main_id] = max(forms.get(main_id, 0), int(w.get("level", 1)))
    return forms


def _weapon_unlock_level(state: dict, kid: int) -> int:
    meta = GRANDKEY_CATALOG["keys"][str(kid)]
    best_wlv = max(_key_forms(state, kid).values(), default=0)
    levels = GRANDKEY_CATALOG.get("levels", {}).get(str(kid), {})
    unlocked = 1
    for lv_str, cfg in levels.items():
        lv = int(lv_str)
        if best_wlv >= int(cfg.get("unlock_weapon_level", 0)):
            # The current row specifies the weapon level to unlock the next rank.
            unlocked = max(unlocked, lv + 1)
    return min(unlocked, int(meta.get("max_level", unlocked)))


def _ensure_grand_keys(state: dict) -> list[dict]:
    now = int(time.time())
    existing = state.get("grand_keys")
    by_id: dict[int, dict] = {}
    if isinstance(existing, list):
        for row in existing:
            if isinstance(row, dict) and int(row.get("id", 0)) in DEFAULT_GRAND_KEY_IDS:
                by_id[int(row["id"])] = row
    keys: list[dict] = []
    for kid in DEFAULT_GRAND_KEY_IDS:
        meta = GRANDKEY_CATALOG["keys"][str(kid)]
        max_lv = int(meta.get("max_level", 1))
        w_unlock = _weapon_unlock_level(state, kid)
        row = by_id.get(kid)
        if row is None:
            row = {
                "id": kid,
                "end_time": 0,
                "unlock_level": w_unlock,
                "scoin_num": 0,
                "level": 1,
                "breach_level": 0,
                "activate_level": 1,
                "skill": None,
            }
        else:
            row["unlock_level"] = min(max_lv, max(int(row.get("unlock_level", 1)), w_unlock, int(row.get("level", 1))))
            row["level"] = min(max_lv, max(1, int(row.get("level", 1))))
            row["activate_level"] = min(max_lv, max(row["level"], int(row.get("activate_level", 1))))
            if row.get("skill") and 0 < row["skill"].get("last_time", 0) <= now:
                row.update(skill=None, end_time=0)
        keys.append(row)
    state["grand_keys"] = keys
    return keys


def _encode_grand_key(row: dict, codec) -> bytes:
    payload = (
        codec.field(1, int(row["id"]))
        + codec.field(2, int(row.get("end_time", 0)))
        + codec.field(3, int(row.get("unlock_level", 1)))
        + codec.field(4, int(row.get("scoin_num", 0)))
        + codec.field(5, int(row.get("level", 1)))
        + codec.field(6, int(row.get("breach_level", 0)))
        + codec.field(7, int(row.get("activate_level", 1)))
    )
    sk = row.get("skill")
    if isinstance(sk, dict) and sk.get("skill_id"):
        sk_wire = (
            codec.field(1, int(sk.get("key_id", row["id"])))
            + codec.field(2, int(sk["skill_id"]))
            + codec.field(3, int(sk.get("last_time", 0)))
        )
        payload += codec.field(8, sk_wire)
    return payload


def get_grand_key(save, body, codec, catalog):
    """GetGrandKeyReq (606) -> GetGrandKeyRsp (607)."""
    try:
        req = codec.decode(body)
        want = set(codec.numeric_list(req, 1))
    except ValueError:
        return 607, codec.field(1, 1), 1

    with save.lock:
        state = deepcopy(save.reload())
        before = deepcopy(state.get("grand_keys"))
        keys = _ensure_grand_keys(state)
        if keys != before:
            replace_state(save, state)
    is_all = not want or 0 in want
    selected = keys if is_all else [k for k in keys if k["id"] in want]
    reply = codec.field(1, 0)
    for row in selected:
        reply += codec.field(2, _encode_grand_key(row, codec))
    reply += codec.field(3, int(is_all))
    return 607, reply, 0


def grand_key_level_up(save, body, codec, catalog):
    """GrandKeyLevelUpReq (853) -> GrandKeyLevelUpRsp (854)."""
    failure = 854, codec.field(1, 1), 1
    try:
        kid = _scalar(codec.decode(body), 1)
        if not kid or str(kid) not in GRANDKEY_CATALOG["keys"]:
            return failure
    except ValueError:
        return failure

    meta = GRANDKEY_CATALOG["keys"][str(kid)]
    max_lv = int(meta.get("max_level", 1))
    with save.lock:
        state = deepcopy(save.reload())
        keys = _ensure_grand_keys(state)
        row = next((k for k in keys if k["id"] == kid), None)
        if row is None or int(row.get("level", 1)) >= max_lv:
            return failure
        next_lv = int(row.get("level", 1)) + 1
        lv_cfg = GRANDKEY_CATALOG.get("levels", {}).get(str(kid), {}).get(str(next_lv), {})
        if (not _key_forms(state, kid) or next_lv > row["unlock_level"]
                or not lv_cfg or not home.pay_cost(state, materials=lv_cfg["materials"])):
            return failure
        row["level"] = next_lv
        row["unlock_level"] = max(int(row.get("unlock_level", 1)), next_lv)
        row["activate_level"] = max(int(row.get("activate_level", 1)), next_lv)
        replace_state(save, state)
    return 854, codec.field(1, 0) + codec.field(2, kid) + codec.field(3, next_lv), 0


def grand_key_reset(save, body, codec, catalog):
    """GrandKeyResetReq (855) -> GrandKeyResetRsp (856)."""
    try:
        kids = codec.numeric_list(codec.decode(body), 1)
        if len(set(kids)) != len(kids) or not set(kids).issubset(DEFAULT_GRAND_KEY_IDS):
            return 856, codec.field(1, 1), 1
    except ValueError:
        return 856, codec.field(1, 1), 1

    with save.lock:
        state = deepcopy(save.reload())
        keys = _ensure_grand_keys(state)
        reset_ids = []
        for row in keys:
            if not kids or row["id"] in kids:
                row["skill"] = None
                row["end_time"] = 0
                reset_ids.append(row["id"])
        replace_state(save, state)
    out_ids = kids if kids else reset_ids
    return 856, codec.field(1, 0) + b"".join(codec.field(2, k) for k in out_ids), 0


def grand_key_breach(save, body, codec, catalog):
    """GrandKeyBreachReq (857) -> GrandKeyBreachRsp (858)."""
    failure = 858, codec.field(1, 1), 1
    try:
        kid = _scalar(codec.decode(body), 1)
        if not kid or str(kid) not in GRANDKEY_CATALOG["keys"]:
            return failure
    except ValueError:
        return failure

    with save.lock:
        state = deepcopy(save.reload())
        keys = _ensure_grand_keys(state)
        row = next((k for k in keys if k["id"] == kid), None)
        # Synchronization requires another distinct form. The 2.9 tables
        # only define synchronization skills, no separate material fee.
        max_breach = len(_key_forms(state, kid)) - 1
        if row is None or int(row.get("breach_level", 0)) >= max_breach:
            return failure
        row["breach_level"] = int(row.get("breach_level", 0)) + 1
        blevel = row["breach_level"]
        replace_state(save, state)
    return 858, codec.field(1, 0) + codec.field(2, kid) + codec.field(3, blevel), 0


def grand_key_activate_skill(save, body, codec, catalog):
    """GrandKeyActivateSkillReq (859) -> GrandKeyActivateSkillRsp (860)."""
    failure = 860, codec.field(1, 1), 1
    try:
        req = codec.decode(body)
        raw_list = req.get(1, [])
        if not raw_list or any(not isinstance(r, bytes) for r in raw_list):
            return failure
    except ValueError:
        return failure

    now = int(time.time())
    with save.lock:
        state = deepcopy(save.reload())
        keys = _ensure_grand_keys(state)
        by_id = {k["id"]: k for k in keys}
        costs, seen = [], set()
        for raw in raw_list:
            try:
                sf = codec.decode(raw)
                kid = _scalar(sf, 1)
                skill_id = _scalar(sf, 2)
                raw_time = _scalar(sf, 3, 0)
            except ValueError:
                return failure
            if raw_time >= 1_000_000_000:
                end_time = raw_time
            elif 1 <= raw_time <= 168:
                end_time = now + raw_time * 3600
            elif raw_time > 168:
                end_time = now + raw_time
            else:
                end_time = now + 3 * 3600
            buff = GRANDKEY_CATALOG["buffs"].get(str(skill_id))
            if (kid in seen or kid not in by_id or not buff or buff["key_id"] != kid
                    or buff["type"] != 1 or not _key_forms(state, kid)
                    or by_id[kid]["level"] < buff["unlock_level"]
                    or by_id[kid].get("breach_level", 0) < buff["breach_level"]
                    or not now < end_time <= 0xffffffff):
                return failure
            seen.add(kid)
            prior = by_id[kid].get("skill") or {}
            if prior.get("skill_id") == skill_id and prior.get("last_time", 0) > now:
                continue
            costs.extend(buff["skill_cost"])
            by_id[kid]["skill"] = {"key_id": kid, "skill_id": skill_id, "last_time": end_time}
            by_id[kid]["end_time"] = end_time
        if not home.pay_cost(state, materials=costs):
            return failure
        replace_state(save, state)
    return 860, codec.field(1, 0), 0


def grand_key_contrast(save, body, codec, catalog):
    """GrandKeyContrastReq (861) -> GrandKeyContrastRsp (862)."""
    failure = 862, codec.field(1, 1), 1
    try:
        uid = _scalar(codec.decode(body), 1)
        if not uid:
            return failure
    except ValueError:
        return failure

    contrasts = GRANDKEY_CATALOG.get("contrasts", {})
    with save.lock:
        state = deepcopy(save.reload())
        weapon = next((w for w in state.get("weapons", []) if int(w.get("unique_id", 0)) == uid), None)
        new_wid = contrasts.get(str(weapon["id"])) if weapon else None
        main = GRANDKEY_CATALOG["weapon_to_main"]
        if not new_wid or any(main.get(str(w["id"])) == main[str(new_wid)] for w in state["weapons"]):
            return failure
        weapon["id"] = int(new_wid)
        _ensure_grand_keys(state)
        replace_state(save, state)
    return 862, codec.field(1, 0) + codec.field(2, uid) + codec.field(3, uid), 0


# ---------------------------------------------------------------------------
# Island Story Sweep (1205, 1207, 1209)
# ---------------------------------------------------------------------------

from modules29.dispatch_jobs import (
    start as island_story_sweep,
    info as get_island_story_sweep_info,
    take as take_island_story_sweep_reward,
)
