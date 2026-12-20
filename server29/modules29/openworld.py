"""JP 2.9 OpenWorld (Sakura Samsara MapId=1 & Schicksal HQ MapId=2) + Mecha + Boss + Cook + GM."""

import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from functools import wraps
import random
from modules29 import world_tech, mecha, daily
import time
from functools import lru_cache
from pathlib import Path

_FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "openworld_catalog.json"

MAP_CYCLES = {
    1: (1, 2, 3, 4),
    2: (11, 12, 13, 14),
}

# OpenworldMapStatus enum
MAP_STATUS_NONE = 0
MAP_STATUS_ACTIVATE = 1
MAP_STATUS_AUTO_ACTIVATE = 2
MAP_STATUS_LOCK = 3

# OpenworldQuestStatus enum
QUEST_NONE = 0
QUEST_DOING = 1
QUEST_FINISH = 2
QUEST_CLOSE = 3

_NOW_WEEK = 604800


@lru_cache(maxsize=1)
def ow_catalog() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _first_int(decoded: dict, tag: int, default: int = 0) -> int:
    vals = decoded.get(tag)
    if not vals:
        return default
    v = vals[0]
    return int(v) if isinstance(v, int) else default


def _int_list(decoded: dict, tag: int) -> list[int]:
    return [int(v) for v in decoded.get(tag, ()) if isinstance(v, int)]


def _reward_transaction(response_id):
    """Serialize a reward operation and roll back its in-memory state on failure."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(save, body, c, catalog):
            with save.lock:
                before = deepcopy(save.reload())
                try:
                    result = fn(save, body, c, catalog)
                except ValueError:
                    save.data = before
                    return response_id, c.field(1, 1), 1
                except Exception:
                    save.data = before
                    raise
                if result[2] != 0:
                    save.data = before
                return result
        return wrapped
    return decorate


def _grant_catalog_reward(state: dict, reward_id: int, catalog, c) -> bytes:
    from modules29 import battle_stage

    rw = (ow_catalog()["rewards"].get(str(int(reward_id)))
          or battle_stage.R30_RULES["rewards"].get(str(int(reward_id))))
    if not rw:
        raise ValueError("missing reward")
    spec = {
        k: int(rw[k])
        for k in ("exp", "scoin", "hcoin", "stamina", "friends_point")
        if int(rw.get(k, 0)) > 0
    }
    items = []
    for it in rw.get("items", ()):
        kind = battle_stage._classify_item(int(it["id"]))
        if kind is None:
            raise ValueError("unknown reward item")
        items.append({"kind": kind, "id": int(it["id"]), "count": int(it["num"])})
    if items:
        spec["items"] = items
    if not spec:
        return b""
    from modules29.daily import apply_timed_reward
    return apply_timed_reward(state, spec, catalog, c)


def _consume_materials(state: dict, costs: list[dict]) -> bool:
    from modules29 import home
    return home.pay_cost(state, materials=((r["id"], r["num"]) for r in costs))


def _default_map_state(map_id: int, captain_lv: int = 80) -> dict:
    cat = ow_catalog()
    mcfg = cat["maps"].get(str(map_id), {})
    default_cycle = MAP_CYCLES[map_id][0]
    default_sp = mcfg.get("default_spawn_point", "Teleport_1" if map_id == 1 else "AreaB_Born")
    default_qlv = 10 if captain_lv >= 50 else 1
    boss_list = [
        {
            "boss_id": int(b["boss_id"]),
            "left_hp": int(b["base_hp"]),
            "clue_progress": 100,
            "search_time": 0,
            "battle_time": 0,
            "is_take_kill_reward": False,
            "location_idx": 1,
            "boss_killed_avatar_list": [],
            "min_kill_time": 0,
        }
        for b in cat["bosses"].values()
    ]
    return {
        "map_id": map_id,
        "status": MAP_STATUS_ACTIVATE if map_id == 1 else MAP_STATUS_NONE,
        "cycle": default_cycle,
        "has_take_finish_reward_cycle": 0,
        "spawn_point": default_sp,
        "finished_events": [],
        "quest_level": default_qlv,
        "quest_star": 0,
        "max_quest_level": default_qlv,
        "quest_is_open": True,
        "day_open_times": 0,
        "refresh_left_times": 99,
        "challenge_score": 0,
        "select_quests": [],
        "active_quests": [],
        "tech_level": 10 if captain_lv >= 50 else 1,
        "tech_exp": 0,
        "tech_skill_point": 20,
        "unlock_skill_list": [1, 2],
        "stage_avatars": [],
        "cook_buffers": [],
        "mecha_buffs": [],
        "mecha_lost_hp": 0,
        "mecha_lost_sp": 0,
        "active_stage": None,
        "boss_hunt": {
            "map_id": map_id,
            "cur_boss_id": int(boss_list[0]["boss_id"]) if boss_list else 0,
            "boss_list": boss_list,
            "last_choose_boss_time": 0,
            "have_take_rating_reward_list": [],
            "is_call_boss": False,
            "killed_boss_id_list": [],
        },
    }


def _set_active_map(ow: dict, map_id: int) -> None:
    mid = int(map_id)
    if mid == 0:
        ow["active_map_id"] = 0
        for k in (1, 2):
            ow["maps"][str(k)]["status"] = MAP_STATUS_NONE
        return
    mid = 2 if mid == 2 else 1
    ow["active_map_id"] = mid
    for k in (1, 2):
        ms = ow["maps"][str(k)]
        ms["status"] = MAP_STATUS_ACTIVATE if k == mid else MAP_STATUS_NONE


def _sync_map2_prereq(ow: dict, state: dict) -> None:
    """Ensure Schicksal HQ prerequisite story 308 is satisfied without triggering Sakura settlement."""
    for sid in _stories_before_cycle(2, 11):
        if sid not in ow["finish_story_ids"]:
            ow["finish_story_ids"].append(sid)
    ow["finish_story_ids"].sort()
    m1 = ow["maps"]["1"]
    if int(m1.get("has_take_finish_reward_cycle", 0)) < 3:
        m1["has_take_finish_reward_cycle"] = 3
    if int(m1.get("cycle", 1)) < 4:
        m1["cycle"] = 4
    _grant_starter_mechas(state)


def _week_start(now):
    # Monday 04:00 UTC+8, shared with duty missions.
    day = daily.business_date(now)
    monday = day - timedelta(days=day.weekday())
    return int(datetime(monday.year, monday.month, monday.day, 4,
                        tzinfo=timezone(timedelta(hours=8))).timestamp())


def _remember_key_quests(ms):
    # The generic reward may raise quest_level before the separate 614 claim.
    finished = {q["id"] for q in ms["active_quests"] if q["status"] in (QUEST_FINISH, QUEST_CLOSE)}
    pending = set(ms.get("pending_key_levels", ()))
    for row in ow_catalog()["quest_levels"][str(ms["map_id"])].values():
        if (row["level"] <= ms["quest_level"] and row["key_quest_id"] in finished
                and row["key_quest_reward"]):
            pending.add(row["level"])
    ms["pending_key_levels"] = sorted(pending.difference(ms.get("claimed_key_quest_levels", ())))


def _roll_week(ow):
    week = _week_start(time.time())
    md = ow["mecha_defense"]
    # Legacy saves have no quest timestamp. Keep their receipts through
    # the current week. Defense has its own dated entry evidence.
    previous = ow.setdefault("week_start", week)
    if week > previous:
        for key in ("1", "2"):
            ms = ow["maps"][key]
            _remember_key_quests(ms)
            ms["active_quests"] = [q for q in ms["active_quests"] if q["status"] != QUEST_CLOSE]
            ms.update(select_quests=[], refresh_left_times=99, day_open_times=0, challenge_score=0)
        ow["week_start"] = week
    if week > previous or (0 < md.get("last_enter_time", 0) < week and not md.get("week_start")):
        md.update(left_enter_times=5, reward_battle_active=False)
    md["week_start"] = ow["week_start"]


def _read_world(save):
    # Persist a rollover even if the player only opens the map and exits.
    with save.lock:
        state = save.reload()
        previous = state.get("openworld", {})
        old = (previous.get("week_start"), previous.get("cook_day"), previous.get("active_map_id"))
        ow = _ensure_ow(state)
        if old != (ow["week_start"], ow["cook_day"], ow["active_map_id"]):
            save.commit()
        return ow


def _unlocked(state, mid):
    cfg = ow_catalog()["maps"].get(str(mid))
    if not cfg or state["main"]["level"] < cfg["unlock_lv"]:
        return False
    required = cfg["unlock_story_id"]
    return not required or required in state.get("openworld", {}).get("finish_story_ids", ())


def _story_ready(state, cfg):
    done = state["openworld"]["finish_story_ids"]
    cycle = ow_catalog()["cycles"][str(cfg["cycle"])]
    return (_unlocked(state, cfg["map_id"]) and state["main"]["level"] >= cycle["level"]
            and (not cycle["need_story"] or cycle["need_story"] in done)
            and all(sid in done for sid in cfg["pre_story"]))


def _ensure_ow(state: dict) -> dict:
    captain_lv = int(state.get("main", {}).get("level", 1) or 1)
    ow = state.setdefault("openworld", {})
    maps = ow.setdefault("maps", {})
    for mid in (1, 2):
        key = str(mid)
        if key not in maps:
            maps[key] = _default_map_state(mid, captain_lv)
            if mid == 2:
                world_tech.initialize(maps[key], state.get("full_tech_preset", False))
        else:
            # Backfill any newly added fields for older saves
            base = _default_map_state(mid, captain_lv)
            for k, v in base.items():
                maps[key].setdefault(k, v)
            for k, v in base["boss_hunt"].items():
                maps[key]["boss_hunt"].setdefault(k, v)
        ms = maps[key]
        # Old resets restored HP without removing the previous kill receipt.
        hunt = ms["boss_hunt"]
        dead = {b["boss_id"] for b in hunt["boss_list"] if b.get("left_hp") == 0}
        hunt["killed_boss_id_list"] = [bid for bid in hunt["killed_boss_id_list"] if bid in dead]
        # Invalid old cross-map jobs cannot be settled or occupy local slots.
        if "quest_schema" not in ms:
            valid = set(ow_catalog()["quests_by_map"][key])
            for field in ("active_quests", "select_quests"):
                ms[field] = [q for q in ms[field] if q.get("id") in valid]
            ms["quest_schema"] = 1
    world_tech.normalize(maps["2"])
    # Enforce single active map (or 0 = both NONE for map-select screen)
    active_mid = ow.get("active_map_id")
    if active_mid not in (0, 1, 2):
        s1 = int(maps["1"].get("status", MAP_STATUS_NONE))
        s2 = int(maps["2"].get("status", MAP_STATUS_NONE))
        active_mid = 2 if (s2 == MAP_STATUS_ACTIVATE and s1 != MAP_STATUS_ACTIVATE) else 1
    ow.setdefault("finish_story_ids", [])
    if active_mid == 2 and not _unlocked(state, 2):
        active_mid = 0
        maps["2"]["active_stage"] = None
    _set_active_map(ow, int(active_mid))
    ow.setdefault("cur_stories", [])
    ow.setdefault("cooks", {})
    day = daily.business_date(time.time()).isoformat()
    if ow.setdefault("cook_day", day) < day:
        ow.update(cook_day=day, cooks={})
    ow.setdefault("mecha_ports", [])
    ow.setdefault("mecha_teams", [{"mecha_list": []}, {"mecha_list": []}, {"mecha_list": []}])
    ow.setdefault("cur_mecha_team_index", 0)
    ow.setdefault("mecha_defense", {"last_enter_time": 0, "left_enter_times": 5, "last_rating": 0})
    _roll_week(ow)
    ow.setdefault("gen_treasure_time", 0)
    state.setdefault("mechas", [])
    return ow


def _map_state(state: dict, map_id: int) -> dict:
    ow = _ensure_ow(state)
    mid = map_id if map_id in (1, 2) else 1
    return ow["maps"][str(mid)]


def _roll_select_quests(map_id: int, count: int = 5, exclude: set[int] | None = None,
                        *, priority=None) -> list[dict]:
    cat = ow_catalog()
    pool = [qid for qid in cat["quests_by_map"].get(str(map_id), ()) if not exclude or qid not in exclude]
    if not pool:
        return []
    k = min(count, len(pool))
    if priority in pool and k:
        pool.remove(priority)
        chosen = [priority] + random.sample(pool, k - 1)
    else:
        chosen = random.sample(pool, k)
    result = []
    for pos, qid in enumerate(chosen, 1):
        qcfg = cat["quests"][str(qid)]
        result.append({
            "id": qid,
            "status": QUEST_NONE,
            "buff_id": int(qcfg.get("buff_id", 0)),
            "debuff_id": int(qcfg.get("debuff_id", 0)),
            "position": pos,
            "finish_challenge_list": [],
        })
    return result


# --- Wire encoders matching JP 2.9 global-metadata.dat tags ---

def _encode_story(row: dict, c) -> bytes:
    return c.field(1, int(row["story_id"])) + c.field(2, int(row.get("story_progress", 0)))


def _encode_quest(row: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(2, int(row["id"])))
    out.extend(c.field(3, int(row.get("status", 0))))
    if int(row.get("buff_id", 0)):
        out.extend(c.field(4, int(row["buff_id"])))
    if int(row.get("debuff_id", 0)):
        out.extend(c.field(5, int(row["debuff_id"])))
    if int(row.get("position", 0)):
        out.extend(c.field(6, int(row["position"])))
    for cid in row.get("finish_challenge_list", ()):
        out.extend(c.field(7, int(cid)))
    return bytes(out)


def _encode_quest_data(ms: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(ms.get("quest_level", 1))))
    out.extend(c.field(2, int(ms.get("quest_star", 0))))
    out.extend(c.field(3, 1 if ms.get("quest_is_open", True) else 0))
    out.extend(c.field(4, int(ms.get("day_open_times", 0))))
    for q in ms.get("active_quests", ()):
        out.extend(c.field(5, _encode_quest(q, c)))
    out.extend(c.field(6, int(ms.get("refresh_left_times", 99))))
    out.extend(c.field(7, 0))  # next_refresh_cost = 0 (offline free refresh)
    out.extend(c.field(9, max(int(ms.get("max_quest_level", 1)), int(ms.get("quest_level", 1)))))
    out.extend(c.field(10, 1))  # is_can_abandon
    out.extend(c.field(11, int(ms.get("challenge_score", 0))))
    return bytes(out)


def _encode_tech_data(ms: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(ms["map_id"])))
    out.extend(c.field(2, int(ms.get("tech_level", 1))))
    out.extend(c.field(3, int(ms.get("tech_exp", 0))))
    out.extend(c.field(4, int(time.time()) + 3600))
    out.extend(c.field(5, int(ms.get("tech_skill_point", 20))))
    for sid in ms.get("unlock_skill_list", ()):
        out.extend(c.field(6, int(sid)))
    return bytes(out)


def _encode_boss(b: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(b["boss_id"])))
    out.extend(c.field(2, int(b.get("left_hp", 0))))
    out.extend(c.field(3, int(b.get("clue_progress", 100))))
    out.extend(c.field(4, int(b.get("search_time", 0))))
    out.extend(c.field(5, int(b.get("battle_time", 0))))
    out.extend(c.field(6, 1 if b.get("is_take_kill_reward") else 0))
    out.extend(c.field(7, int(b.get("location_idx", 1))))
    for aid in b.get("boss_killed_avatar_list", ()):
        out.extend(c.field(9, int(aid)))
    if int(b.get("min_kill_time", 0)):
        out.extend(c.field(11, int(b["min_kill_time"])))
    return bytes(out)


def _encode_boss_hunt(bh: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(bh.get("map_id", 1))))
    out.extend(c.field(2, int(bh.get("cur_boss_id", 0))))
    for b in bh.get("boss_list", ()):
        out.extend(c.field(3, _encode_boss(b, c)))
    out.extend(c.field(4, int(bh.get("last_choose_boss_time", 0))))
    for rid in bh.get("have_take_rating_reward_list", ()):
        out.extend(c.field(5, int(rid)))
    out.extend(c.field(6, 1 if bh.get("is_call_boss") else 0))
    for bid in bh.get("killed_boss_id_list", ()):
        out.extend(c.field(7, int(bid)))
    return bytes(out)


def _encode_map_brief(ms: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(ms["map_id"])))
    out.extend(c.field(2, int(ms.get("status", MAP_STATUS_ACTIVATE))))
    out.extend(c.field(4, int(ms["cycle"])))
    out.extend(c.field(5, int(ms.get("quest_level", 1))))
    out.extend(c.field(6, int(ms.get("has_take_finish_reward_cycle", 0))))
    return bytes(out)


def _encode_stage_avatar(row: dict, c) -> bytes:
    out = bytearray()
    out.extend(c.field(1, int(row["avatar_id"])))
    out.extend(c.field(2, int(row.get("hp_percent", 100))))
    out.extend(c.field(3, int(row.get("sp_percent", 0))))
    out.extend(c.field(4, int(row.get("revive_time", 0))))
    return bytes(out)


def _decode_stage_avatars(raw_list: list, c) -> list[dict]:
    out = []
    for raw in raw_list:
        if not isinstance(raw, (bytes, bytearray)):
            continue
        d = c.decode(raw)
        aid = _first_int(d, 1, 0)
        if aid > 0:
            out.append({
                "avatar_id": aid,
                "hp_percent": _first_int(d, 2, 100),
                "sp_percent": _first_int(d, 3, 0),
                "revive_time": _first_int(d, 4, 0),
            })
    return out


# =====================================================================
# 1. Core NewOpenWorld & Map/Cycle Handlers
# =====================================================================

def get_new_openworld(save, body, c, catalog):
    """1051/1052 GetNewOpenworldReq/Rsp."""
    req = c.decode(body)
    data_type = _first_int(req, 1, 0)
    ow = _read_world(save)
    out = bytearray()
    out.extend(c.field(1, 0))  # retcode
    out.extend(c.field(2, data_type))
    for mid in (1, 2):
        ms = ow["maps"][str(mid)]
        out.extend(c.field(3, _encode_map_brief(ms, c)))
    out.extend(c.field(4, ow["week_start"] + _NOW_WEEK))  # next_refresh_time
    out.extend(c.field(6, ow["week_start"] & 0x7FFFFFFF))  # global_random_seed
    out.extend(c.field(7, ow["week_start"] + _NOW_WEEK * 4))  # close_time
    for cid, eat_num in sorted(ow.get("cooks", {}).items()):
        out.extend(c.field(8, c.field(1, int(cid)) + c.field(2, int(eat_num))))
    out.extend(c.field(9, 1))  # quest_theme_index
    for mid in (1, 2):
        out.extend(c.field(10, _encode_tech_data(ow["maps"][str(mid)], c)))
    for port in ow.get("mecha_ports", ()):
        out.extend(c.field(11, c.field(1, int(port["slot"])) + c.field(2, int(port["mecha_id"]))))
    return 1052, bytes(out), 0


# JP OpenWorldMap.MapType 3 has no OpenWorldCycleData row. Keep the
# shared stage messages away from _map_state's legacy Sakura fallback.
DIRAC_MAP = 301


def _stage_map(state, mid):
    if mid != DIRAC_MAP:
        return _map_state(state, mid) if _unlocked(state, mid) else None
    from . import ow_endless
    rt, _, _ = ow_endless._ensure_runtime(state)
    if rt is None:
        return None
    return rt.setdefault("stage_map", {"map_id": mid, "seed": rt["random_seed"]})


def get_openworld_map(save, body, c, catalog):
    """1053/1054 GetOpenworldMapReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    if mid == DIRAC_MAP:
        ms = _stage_map(deepcopy(state), mid)
        if ms is None:
            return 1054, c.field(1, 1), 1
        out = c.field(1, 0) + c.field(2, mid) + c.field(5, ms["seed"])
        if ms.get("spawn_point"):
            out += c.field(6, ms["spawn_point"].encode("utf-8"))
        return 1054, out + c.field(9, MAP_STATUS_ACTIVATE), 0
    if mid not in (1, 2):
        return 1054, c.field(1, 1), 1
    ow = _read_world(save)
    ms = ow["maps"][str(mid)]
    out = bytearray()
    out.extend(c.field(1, 0))  # retcode
    out.extend(c.field(2, mid))
    out.extend(c.field(3, int(ms["cycle"])))
    for eid in ms.get("finished_events", ()):
        out.extend(c.field(4, c.field(1, int(eid))))
    out.extend(c.field(5, ow["week_start"] & 0x7FFFFFFF))  # event_random_seed
    sp = ms.get("spawn_point", "")
    if sp:
        out.extend(c.field(6, sp.encode("utf-8") if isinstance(sp, str) else sp))
    out.extend(c.field(9, int(ms.get("status", MAP_STATUS_ACTIVATE))))
    out.extend(c.field(11, _encode_quest_data(ms, c)))
    out.extend(c.field(12, _encode_tech_data(ms, c)))
    out.extend(c.field(13, int(ms.get("has_take_finish_reward_cycle", 0))))
    if mid == 1:
        out.extend(c.field(15, _encode_boss_hunt(ms["boss_hunt"], c)))
    return 1054, bytes(out), 0


def get_openworld_story(save, body, c, catalog):
    """1055/1056 GetOpenworldStoryReq/Rsp."""
    c.decode(body)
    state = save.reload()
    ow = _ensure_ow(state)
    out = bytearray(c.field(1, 0))
    for sid in ow.get("finish_story_ids", ()):
        out.extend(c.field(2, int(sid)))
    for row in ow.get("cur_stories", ()):
        out.extend(c.field(3, _encode_story(row, c)))
    return 1056, bytes(out), 0


@_reward_transaction(1060)
def activate_openworld_map(save, body, c, catalog):
    """1059/1060 ActivateOpenworldMapReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    if mid not in (1, 2):
        return 1060, c.field(1, 1) + c.field(2, mid), 1
    state = save.reload()
    ow = _ensure_ow(state)
    if not _unlocked(state, mid):
        return 1060, c.field(1, 1) + c.field(2, mid), 1
    _set_active_map(ow, mid)
    if mid == 2:
        _grant_starter_mechas(state)
    save.commit()
    return 1060, c.field(1, 0) + c.field(2, mid), 0


def get_openworld_legacy(save, body, c, catalog):
    """501/502 GetOpenworldReq/Rsp (legacy Sakura Samsara mirror)."""
    req = c.decode(body)
    data_type = _first_int(req, 1, 0)
    ow = _read_world(save)
    ms = ow["maps"]["1"]
    now = int(time.time())
    out = bytearray()
    out.extend(c.field(1, 0))
    out.extend(c.field(2, data_type))
    out.extend(c.field(3, int(ms["cycle"])))
    for sid in ow.get("finish_story_ids", ()):
        out.extend(c.field(4, int(sid)))
    for row in ow.get("cur_stories", ()):
        out.extend(c.field(5, _encode_story(row, c)))
    for eid in ms.get("finished_events", ()):
        out.extend(c.field(6, c.field(1, int(eid))))
    out.extend(c.field(7, ow["week_start"] & 0x7FFFFFFF))
    out.extend(c.field(8, ow["week_start"] + _NOW_WEEK))
    sp = ms.get("spawn_point", "Teleport_1")
    if sp:
        out.extend(c.field(9, sp.encode("utf-8") if isinstance(sp, str) else sp))
    out.extend(c.field(11, ow["week_start"] & 0x7FFFFFFF))
    out.extend(c.field(12, ow["week_start"] + _NOW_WEEK * 4))
    out.extend(c.field(13, int(ms.get("has_take_finish_reward_cycle", 0))))
    for cid, eat_num in sorted(ow.get("cooks", {}).items()):
        out.extend(c.field(14, c.field(1, int(cid)) + c.field(2, int(eat_num))))
    out.extend(c.field(15, int(ms.get("tech_level", 1))))
    out.extend(c.field(16, int(ms.get("tech_exp", 0))))
    out.extend(c.field(17, now + 3600))
    out.extend(c.field(19, 15))
    out.extend(c.field(20, 0))
    out.extend(c.field(21, _encode_quest_data(ms, c)))
    return 502, bytes(out), 0


def get_activity_openworld(save, body, c, catalog):
    """545/546 GetActivityOpenworldReq/Rsp."""
    c.decode(body)
    ow = _ensure_ow(save.reload())
    return 546, c.field(1, 0) + c.field(2, 0) + c.field(3, int(ow.get("gen_treasure_time", 0))), 0


@_reward_transaction(548)
def gen_activity_treasure(save, body, c, catalog):
    """547/548 GenActivityOpenworldTreasureReq/Rsp."""
    c.decode(body)
    state = save.reload()
    ow = _ensure_ow(state)
    now = int(time.time())
    ow["gen_treasure_time"] = now
    save.commit()
    return 548, c.field(1, 0) + c.field(2, now), 0


# =====================================================================
# 2. Story & Cycle Progression Handlers
# =====================================================================

@_reward_transaction(504)
def accept_story(save, body, c, catalog):
    """503/504 AcceptOpenworldStoryReq/Rsp."""
    req = c.decode(body)
    sid = _first_int(req, 1, 0)
    cat = ow_catalog()
    if str(sid) not in cat["stories"]:
        return 504, c.field(1, 1) + c.field(2, sid), 1
    state = save.reload()
    ow = _ensure_ow(state)
    if sid in ow["finish_story_ids"]:
        return 504, c.field(1, 0) + c.field(2, sid), 0
    if not _story_ready(state, cat["stories"][str(sid)]):
        return 504, c.field(1, 1) + c.field(2, sid), 1
    if not any(int(r["story_id"]) == sid for r in ow["cur_stories"]):
        ow["cur_stories"].append({"story_id": sid, "story_progress": 0})
        save.commit()
    return 504, c.field(1, 0) + c.field(2, sid), 0


@_reward_transaction(506)
def set_story_progress(save, body, c, catalog):
    """505/506 SetOpenworldStoryProgressReq/Rsp."""
    req = c.decode(body)
    sid = _first_int(req, 1, 0)
    progress = _first_int(req, 2, 0)
    cat = ow_catalog()
    scfg = cat["stories"].get(str(sid))
    if not scfg:
        return 506, c.field(1, 1) + c.field(2, sid), 1
    state = save.reload()
    ow = _ensure_ow(state)
    row = next((r for r in ow["cur_stories"] if int(r["story_id"]) == sid), None)
    if sid in ow["finish_story_ids"]:
        return 506, c.field(1, 0) + c.field(2, sid), 0
    if row is None or not _story_ready(state, scfg) or not 0 <= progress <= scfg["max_count"]:
        return 506, c.field(1, 1) + c.field(2, sid), 1
    row["story_progress"] = min(int(scfg["max_count"]), max(int(row["story_progress"]), progress))
    save.commit()
    return 506, c.field(1, 0) + c.field(2, sid), 0


@_reward_transaction(508)
def take_story_reward(save, body, c, catalog):
    """507/508 TakeOpenworldStoryRewardReq/Rsp."""
    req = c.decode(body)
    sid = _first_int(req, 1, 0)
    cat = ow_catalog()
    scfg = cat["stories"].get(str(sid))
    if not scfg:
        return 508, c.field(1, 1) + c.field(3, sid), 1
    state = save.reload()
    ow = _ensure_ow(state)
    row = next((r for r in ow["cur_stories"] if r["story_id"] == sid), None)
    if sid not in ow["finish_story_ids"] and (
            not row or row["story_progress"] < scfg["max_count"] or not _story_ready(state, scfg)):
        return 508, c.field(1, 1) + c.field(3, sid), 1
    ow["cur_stories"] = [r for r in ow["cur_stories"] if int(r["story_id"]) != sid]
    rw_wire = b""
    if sid not in ow["finish_story_ids"]:
        ow["finish_story_ids"].append(sid)
        rid = int(scfg.get("reward_id", 0))
        if scfg.get("map_id") == 2:
            world_tech.reward(ow["maps"]["2"], cat["rewards"].get(str(rid),{}))
        if rid > 0:
            rw_wire = _grant_catalog_reward(state, rid, catalog, c)
    # Auto-advance cycle when end_story of current cycle is completed
    mid = int(scfg.get("map_id", 1))
    if mid in (1, 2):
        ms = ow["maps"][str(mid)]
        valid_cycles = MAP_CYCLES[mid]
        for cyc in valid_cycles:
            ccfg = cat["cycles"].get(str(cyc))
            if ccfg and cyc > int(ms["cycle"]) and int(ccfg["need_story"]) in ow["finish_story_ids"]:
                ms["cycle"] = cyc
    save.commit()
    out = bytearray(c.field(1, 0))
    if rw_wire:
        out.extend(c.field(2, rw_wire))
    out.extend(c.field(3, sid))
    return 508, bytes(out), 0


@_reward_transaction(542)
def take_cycle_finish_reward(save, body, c, catalog):
    """541/542 TakeOpenworldCycleFinishRewardReq/Rsp."""
    req = c.decode(body)
    cyc = _first_int(req, 1, 1)
    mid = _first_int(req, 2, 1)
    cat = ow_catalog()
    ccfg = cat["cycles"].get(str(cyc))
    if not ccfg:
        return 542, c.field(1, 1) + c.field(3, mid) + c.field(4, cyc), 1
    state = save.reload()
    if mid != ccfg["map_id"] or not _unlocked(state, mid):
        return 542, c.field(1, 1), 1
    ms = _map_state(state, mid)
    rw_wire = b""
    if int(ms.get("has_take_finish_reward_cycle", 0)) < cyc:
        previous = int(ms["has_take_finish_reward_cycle"])
        expected = next((x for x in MAP_CYCLES[mid] if x > previous), None)
        if cyc != expected or ccfg["end_story"] not in state["openworld"]["finish_story_ids"]:
            return 542, c.field(1, 1), 1
        rid = int(ccfg.get("finish_reward", 0))
        if rid > 0:
            rw_wire = _grant_catalog_reward(state, rid, catalog, c)
        ms["has_take_finish_reward_cycle"] = cyc
        save.commit()
    out = bytearray(c.field(1, 0))
    if rw_wire:
        out.extend(c.field(2, rw_wire))
    out.extend(c.field(3, int(ms["map_id"])))
    out.extend(c.field(4, cyc))
    return 542, bytes(out), 0


# =====================================================================
# 3. Stage, Exploration, Spawn Point & Event Collection Handlers
# =====================================================================

def get_openworld_stage(save, body, c, catalog):
    """511/512 GetOpenworldStageReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    ms = _stage_map(state, mid)
    if ms is None:
        return 512, c.field(1, 1), 1
    out = bytearray(c.field(1, 0))
    for row in ms.get("stage_avatars", ()):
        out.extend(c.field(2, _encode_stage_avatar(row, c)))
    for buf in ms.get("cook_buffers", ()):
        out.extend(c.field(3, int(buf)))
    out.extend(c.field(4, int(ms["map_id"])))
    for mbuf in ms.get("mecha_buffs", ()):
        out.extend(c.field(5, int(mbuf)))
    out.extend(c.field(6, int(ms.get("mecha_lost_hp", 0))))
    out.extend(c.field(7, int(ms.get("mecha_lost_sp", 0))))
    return 512, bytes(out), 0


@_reward_transaction(514)
def stage_begin(save, body, c, catalog):
    """513/514 OpenworldStageBeginReq/Rsp."""
    from modules29 import dispatch_jobs
    req = c.decode(body)
    avatars = c.numeric_list(req, 1)
    area_id = _first_int(req, 2, 101)
    mid = _first_int(req, 3, DIRAC_MAP if 3011 <= area_id <= 3018 else (1 if area_id < 200 else 2))
    state = save.reload()
    ms = _stage_map(state, mid)
    if ms is None or not 1 <= len(avatars) <= 3 or not dispatch_jobs.team(state, avatars):
        return 514, c.field(1, 1), 1
    ms["active_stage"] = {"map_id": int(ms["map_id"]), "area_id": area_id, "avatar_ids": avatars}
    save.commit()
    out = bytearray(c.field(1, 0))
    for aid in avatars:
        out.extend(c.field(2, aid))
    out.extend(c.field(3, int(ms["map_id"])))
    return 514, bytes(out), 0


@_reward_transaction(516)
def stage_end(save, body, c, catalog):
    """515/516 OpenworldStageEndReq/Rsp."""
    req = c.decode(body)
    end_status = _first_int(req, 1, 1)
    mid = _first_int(req, 6, 1)
    state = save.reload()
    ms = _stage_map(state, mid)
    if ms is None:
        return 516, c.field(1, 1), 1
    avatars = _decode_stage_avatars(req.get(4, ()), c)
    if avatars:
        ids = {a["avatar_id"] for a in avatars}
        roster = (ms.get("active_stage") or {}).get("avatar_ids", ())
        if len(ids) != len(avatars) or not ids.issubset(roster):
            return 516, c.field(1, 1), 1
        by_id = {int(a["avatar_id"]): a for a in ms.get("stage_avatars", ())}
        for row in avatars:
            by_id[int(row["avatar_id"])] = row
        ms["stage_avatars"] = list(by_id.values())
    if 7 in req:
        ms["mecha_lost_hp"] = _first_int(req, 7, 0)
    if 8 in req:
        ms["mecha_lost_sp"] = _first_int(req, 8, 0)
    ms["active_stage"] = None
    if mid == DIRAC_MAP:
        from . import ow_endless
        rt = state["ow_endless_runtime"]
        rt.pop("pending_card", None)
        rt.pop("sea_area", None)
        if rt.get("active_battle"):
            rt["active_battle"] = None
            ow_endless._clear_single_battle_buffs(rt)
    save.commit()
    return 516, c.field(1, 0) + c.field(2, end_status) + c.field(3, int(ms["map_id"])), 0


@_reward_transaction(538)
def report_spawn_point(save, body, c, catalog):
    """537/538 ReportOpenworldSpawnPointReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 5, 1)
    raw_sp = req.get(1, [b""])[0]
    sp_str = raw_sp.decode("utf-8", errors="ignore") if isinstance(raw_sp, (bytes, bytearray)) else str(raw_sp or "")
    state = save.reload()
    ms = _stage_map(state, mid)
    if ms is None:
        return 538, c.field(1, 1), 1
    if sp_str:
        ms["spawn_point"] = sp_str
    avatars = _decode_stage_avatars(req.get(2, ()), c)
    if avatars:
        by_id = {int(a["avatar_id"]): a for a in ms.get("stage_avatars", ())}
        for row in avatars:
            by_id[int(row["avatar_id"])] = row
        ms["stage_avatars"] = list(by_id.values())
    save.commit()
    out = bytearray(c.field(1, 0))
    out.extend(c.field(2, int(ms["map_id"])))
    if sp_str:
        out.extend(c.field(3, sp_str.encode("utf-8")))
    return 538, bytes(out), 0


@_reward_transaction(510)
def take_event_reward(save, body, c, catalog):
    """509/510 TakeOpenworldEventRewardReq/Rsp."""
    from modules29 import battle_stage

    req = c.decode(body)
    eid = _first_int(req, 1, 0)
    mid = _first_int(req, 3, 1)
    state = save.reload()
    if not _unlocked(state, mid):
        return 510, c.field(1, 1), 1
    ms = _map_state(state, mid)
    if eid <= 0 or eid in ms["finished_events"]:
        return 510, c.field(1, 1), 1
    ms["finished_events"].append(eid)
    # Grant client-reported DropItem items (tag 1 = item_id, tag 3 = num)
    items = []
    for raw in req.get(2, ()):
        if not isinstance(raw, (bytes, bytearray)):
            continue
        d = c.decode(raw)
        iid = _first_int(d, 1, 0)
        num = _first_int(d, 3, 1)
        if iid > 0 and num > 0:
            kind = battle_stage._classify_item(iid)
            if kind is None:
                raise ValueError("unknown event item")
            items.append({"kind": kind, "id": iid, "count": num})
    if items:
        from modules29.daily import apply_timed_reward
        apply_timed_reward(state, {"items": items}, catalog, c)
        world_tech.reward(ms, {"items": items}, minimum=0)
    save.commit()
    return 510, c.field(1, 0) + c.field(2, eid) + c.field(3, int(ms["map_id"])), 0


# =====================================================================
# 4. Exorcism Quests (驱魔委托) Handlers
# =====================================================================

def _quest_map(state, mid, qid=None):
    if not _unlocked(state, mid):
        raise ValueError("locked map")
    if qid is not None and ow_catalog()["quests"].get(str(qid), {}).get("map_id") != mid:
        raise ValueError("wrong quest map")
    return _map_state(state, mid)


def _offers(ms, refresh=False):
    mid = ms["map_id"]
    used = {q["id"] for q in ms["active_quests"]}
    # Older clients could leave already closed IDs in the selection.
    allowed = set(ow_catalog()["quests_by_map"][str(mid)]) - used
    pool = [q for q in ms["select_quests"] if q["id"] in allowed]
    if refresh or not pool:
        # Offline rotation reserves one offer for the earliest available key
        # quest. Never replace an existing offer when a client simply reopens.
        paid = set(ms.get("claimed_key_quest_levels", ())) | set(ms.get("pending_key_levels", ()))
        levels = ow_catalog()["quest_levels"][str(mid)].values()
        priority = next((r["key_quest_id"] for r in sorted(levels, key=lambda r: r["level"])
                         if r["level"] <= ms["quest_level"] and r["level"] not in paid
                         and r["key_quest_reward"] and r["key_quest_id"] in allowed), None)
        pool = _roll_select_quests(mid, 5, used, priority=priority)
    ms["select_quests"] = pool
    return pool


@_reward_transaction(526)
def open_quest(save, body, c, catalog):
    """525/526 OpenOpenworldQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    ms = _quest_map(state, mid)
    ms["quest_is_open"] = True
    _offers(ms)
    save.commit()
    return 526, c.field(1, 0), 0


@_reward_transaction(528)
def get_select_quest(save, body, c, catalog):
    """527/528 GetOpenworldSelectQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    ms = _quest_map(state, mid)
    _offers(ms)
    save.commit()
    out = bytearray(c.field(1, 0))
    for q in ms["select_quests"]:
        out.extend(c.field(2, _encode_quest(q, c)))
    return 528, bytes(out), 0


@_reward_transaction(530)
def choose_quest(save, body, c, catalog):
    """529/530 ChooseOpenworldQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    qid = _first_int(req, 2, 0)
    cat = ow_catalog()
    qcfg = cat["quests"].get(str(qid))
    if not qcfg:
        return 530, c.field(1, 1), 1
    state = save.reload()
    ms = _quest_map(state, mid, qid)
    existing = next((q for q in ms["active_quests"] if q["id"] == qid), None)
    if existing:
        if existing["status"] == QUEST_CLOSE:
            return 530, c.field(1, 1), 1
        return 530, c.field(1, 0) + c.field(2, _encode_quest(existing, c)), 0
    picked = next((q for q in ms["select_quests"] if q["id"] == qid), None)
    live = [q for q in ms["active_quests"] if q["status"] != QUEST_CLOSE]
    slots = cat["maps"][str(mid)]["quest_slot_num"]
    used = sum(cat["quests"].get(str(q["id"]), {}).get("slot_cost", 1) for q in live)
    cost = qcfg["stamina_cost"]
    if (not picked or not ms["quest_is_open"] or used + qcfg["slot_cost"] > slots
            or state["main"]["stamina"] < cost):
        return 530, c.field(1, 1), 1
    state["main"]["stamina"] -= cost
    position = next(i for i in range(1, slots + 1) if all(q.get("position") != i for q in live))
    ms["select_quests"].remove(picked)
    picked.update(status=QUEST_DOING, charged=cost, position=position)
    ms["active_quests"].append(picked)
    save.commit()
    return 530, c.field(1, 0) + c.field(2, _encode_quest(picked, c)), 0


@_reward_transaction(532)
def refresh_quest(save, body, c, catalog):
    """531/532 RefreshOpenworldQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    ms = _quest_map(state, mid)
    if ms["refresh_left_times"] <= 0 or not _offers(ms, refresh=True):
        return 532, c.field(1, 1), 1
    ms["refresh_left_times"] -= 1
    save.commit()
    out = bytearray(c.field(1, 0))
    for q in ms["select_quests"]:
        out.extend(c.field(2, _encode_quest(q, c)))
    out.extend(c.field(3, int(ms["refresh_left_times"])))
    out.extend(c.field(4, 0))
    out.extend(c.field(5, int(ms["map_id"])))
    return 532, bytes(out), 0


@_reward_transaction(540)
def finish_quest(save, body, c, catalog):
    """539/540 FinishOpenworldQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    qid = _first_int(req, 2, 0)
    cost_time = _first_int(req, 3, 10)
    challenges = _int_list(req, 4)
    state = save.reload()
    ms = _quest_map(state, mid, qid)
    q = next((x for x in ms.get("active_quests", ()) if int(x["id"]) == qid), None)
    if q is None or int(q.get("status", 0)) not in (QUEST_DOING, QUEST_FINISH):
        return 540, c.field(1, 1), 1
    if q.get("status") == QUEST_DOING:
        from modules29 import story_missions
        # Only completed work counts. Legacy jobs have no recorded debit.
        daily.record_way(state, 17, q.get("charged", 0))
        story_missions.record_event(state, 266, mid)
        if mid == 1:
            daily.record_way(state, 101)
        q["status"] = QUEST_FINISH
        q["finish_challenge_list"] = challenges
        save.commit()
    else:
        challenges = q.get("finish_challenge_list", [])
    out = bytearray(c.field(1, 0))
    out.extend(c.field(2, qid))
    out.extend(c.field(3, cost_time))
    for ch in challenges:
        out.extend(c.field(4, ch))
    return 540, bytes(out), 0


@_reward_transaction(534)
def take_quest_reward(save, body, c, catalog):
    """533/534 TakeOpenworldQuestRewardReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    qid = _first_int(req, 2, 0)
    cat = ow_catalog()
    qcfg = cat["quests"].get(str(qid))
    state = save.reload()
    ms = _quest_map(state, mid, qid)
    old_lv = int(ms.get("quest_level", 1))
    rw_wire = b""
    q = next((x for x in ms.get("active_quests", ()) if int(x["id"]) == qid), None)
    if q is None or not qcfg:
        return 534, c.field(1, 1), 1
    if q["status"] == QUEST_CLOSE:
        return 534, c.field(1, 0) + c.field(4, 0) + c.field(5, ms["challenge_score"]) + c.field(6, old_lv), 0
    if q["status"] != QUEST_FINISH:
        return 534, c.field(1, 1), 1
    q["status"] = QUEST_CLOSE
    if qcfg["reward_id"] > 0:
        rw_wire = _grant_catalog_reward(state, int(qcfg["reward_id"]), catalog, c)
    if mid == 2:
        # Offline HQ research credit, never mint extra inventory chips.
        minimum = max(1, (qcfg["stamina_cost"] + 4) // 5)
        world_tech.reward(ms, cat["rewards"].get(str(qcfg["reward_id"]), {}), minimum=minimum)
    add_star = max(1, qcfg["rarity"])
    ms["quest_star"] = int(ms.get("quest_star", 0)) + add_star
    # Level up adventure level if threshold met
    qlv_map = cat["quest_levels"].get(str(ms["map_id"]), {})
    while str(ms["quest_level"]) in qlv_map and ms["quest_level"] < 30:
        need = int(qlv_map[str(ms["quest_level"])]["need_star"])
        if ms["quest_star"] >= need:
            ms["quest_star"] -= need
            ms["quest_level"] += 1
        else:
            break
    ms["max_quest_level"] = max(int(ms.get("max_quest_level", 1)), int(ms["quest_level"]))
    ms["challenge_score"] = int(ms.get("challenge_score", 0)) + 100
    save.commit()
    out = bytearray(c.field(1, 0))
    if rw_wire:
        out.extend(c.field(2, rw_wire))
    out.extend(c.field(4, add_star))
    out.extend(c.field(5, int(ms["challenge_score"])))
    out.extend(c.field(6, old_lv))
    return 534, bytes(out), 0


@_reward_transaction(536)
def abandon_quest(save, body, c, catalog):
    """535/536 AbandonOpenworldQuestReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    qid = _first_int(req, 2, 0)
    state = save.reload()
    ms = _quest_map(state, mid, qid)
    quest = next((q for q in ms["active_quests"] if q["id"] == qid), None)
    if not quest or quest["status"] != QUEST_DOING:
        return 536, c.field(1, 1), 1
    state["main"]["stamina"] += quest.get("charged", 0)
    ms["active_quests"].remove(quest)
    save.commit()
    return 536, c.field(1, 0), 0


@_reward_transaction(615)
def take_key_quest_reward(save, body, c, catalog):
    """614/615 TakeOpenworldKeyQuestRewardReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    cat = ow_catalog()
    state = save.reload()
    ms = _quest_map(state, mid)
    _remember_key_quests(ms)
    if not ms["pending_key_levels"]:
        return 615, c.field(1, 1), 1
    level = ms["pending_key_levels"].pop(0)
    rid = cat["quest_levels"][str(mid)][str(level)]["key_quest_reward"]
    rw_wire = _grant_catalog_reward(state, rid, catalog, c)
    ms.setdefault("claimed_key_quest_levels", []).append(level)
    save.commit()
    out = bytearray(c.field(1, 0))
    if rw_wire:
        out.extend(c.field(2, rw_wire))
    out.extend(c.field(3, level))
    out.extend(c.field(4, int(ms["quest_star"])))
    return 615, bytes(out), 0


# =====================================================================
# 5. Peripheral Systems: Cooking, Tech Skills, Boss Hunt, Mecha
# =====================================================================

@_reward_transaction(544)
def eat_cook(save, body, c, catalog):
    """543/544 EatOpenworldCookReq/Rsp."""
    req = c.decode(body)
    cook_id = _first_int(req, 1, 0)
    avatar_id = _first_int(req, 2, 0)
    mid = _first_int(req, 3, 1)
    cat = ow_catalog()
    ccfg = cat["cooks"].get(str(cook_id))
    if not ccfg:
        return 544, c.field(1, 1), 1
    state = save.reload()
    ow = _ensure_ow(state)
    ms = _quest_map(state, mid)
    cooks = ow.setdefault("cooks", {})
    if (ms["quest_level"] < ccfg["unlock_lv"]
            or (avatar_id and not any(a["id"] == avatar_id and a["star"] for a in state["avatars"]))
            or (ccfg["daily_times"] and cooks.get(str(cook_id), 0) >= ccfg["daily_times"])
            or not _consume_materials(state, ccfg["costs"])):
        return 544, c.field(1, 1), 1
    cooks[str(cook_id)] = int(cooks.get(str(cook_id), 0)) + 1
    eff = int(ccfg.get("effect_param", cook_id))
    if eff not in ms["cook_buffers"]:
        ms["cook_buffers"].append(eff)
    if avatar_id > 0:
        found = False
        for row in ms.get("stage_avatars", ()):
            if int(row["avatar_id"]) == avatar_id:
                row["hp_percent"] = 100
                row["sp_percent"] = 100
                row["revive_time"] = 0
                found = True
        if not found:
            ms["stage_avatars"].append({"avatar_id": avatar_id, "hp_percent": 100, "sp_percent": 100, "revive_time": 0})
    save.commit()
    return 544, c.field(1, 0), 0


@_reward_transaction(1058)
def unlock_tech_skill(save, body, c, catalog):
    """1057/1058 UnlockOpenworldTechSkillReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    skill_id = _first_int(req, 2, 0)
    state = save.reload()
    ms = _map_state(state, mid)
    if mid == 2:
        if not world_tech.learn(ms, skill_id, state["openworld"]["finish_story_ids"]):
            return 1058, c.field(1, 1) + c.field(2, skill_id), 1
        save.commit()
    elif mid != 1 or str(skill_id) not in ow_catalog()["tech_skills"] or skill_id in ms["unlock_skill_list"] or ms["tech_skill_point"] < 1:
        return 1058, c.field(1, 1) + c.field(2, skill_id), 1
    else:
        ms["unlock_skill_list"].append(skill_id)
        ms["tech_skill_point"] = max(0, int(ms.get("tech_skill_point", 0)) - 1)
        save.commit()
    return 1058, c.field(1, 0) + c.field(2, skill_id), 0


@_reward_transaction(1713)
def choose_boss(save, body, c, catalog):
    """1712/1713 ChooseOpenworldBossReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    boss_id = _first_int(req, 2, 0)
    state = save.reload()
    ms = _quest_map(state, mid)
    bh = ms["boss_hunt"]
    if not any(b["boss_id"] == boss_id and b["left_hp"] > 0 for b in bh["boss_list"]):
        return 1713, c.field(1, 1), 1
    bh["cur_boss_id"] = boss_id
    bh["last_choose_boss_time"] = int(time.time())
    bh["is_call_boss"] = True
    save.commit()
    return 1713, c.field(1, 0) + c.field(2, int(ms["map_id"])) + c.field(3, boss_id), 0


@_reward_transaction(1715)
def update_boss_status(save, body, c, catalog):
    """1714/1715 UpdateOpenworldBossStatusReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    left_hp = _first_int(req, 2, 0)
    battle_time = _first_int(req, 3, 0)
    loc_idx = _first_int(req, 4, 1)
    state = save.reload()
    ms = _quest_map(state, mid)
    bh = ms["boss_hunt"]
    cur_bid = int(bh.get("cur_boss_id", 0))
    if not bh.get("is_call_boss") or req.get(2) != [left_hp]:
        return 1715, c.field(1, 1), 1
    for b in bh.get("boss_list", ()):
        if int(b["boss_id"]) == cur_bid and 0 <= left_hp <= b["left_hp"]:
            b["left_hp"] = left_hp
            b.pop("stage_reset", None)
            b["battle_time"] = battle_time
            b["location_idx"] = loc_idx
            if left_hp == 0 and int(b["boss_id"]) not in bh["killed_boss_id_list"]:
                bh["killed_boss_id_list"].append(int(b["boss_id"]))
                bh["is_call_boss"] = False
                if battle_time > 0:
                    prev = int(b.get("min_kill_time", 0))
                    b["min_kill_time"] = battle_time if prev == 0 else min(prev, battle_time)
            break
    else:
        return 1715, c.field(1, 1), 1
    save.commit()
    return 1715, c.field(1, 0) + c.field(2, int(ms["map_id"])), 0


@_reward_transaction(1717)
def update_boss_search_time(save, body, c, catalog):
    """1716/1717 UpdateOpenworldBossSearchTimeReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    search_time = _first_int(req, 2, 0)
    state = save.reload()
    ms = _quest_map(state, mid)
    bh = ms["boss_hunt"]
    cur_bid = int(bh.get("cur_boss_id", 0))
    for b in bh.get("boss_list", ()):
        if int(b["boss_id"]) == cur_bid:
            b["search_time"] = search_time
            b["clue_progress"] = 100
            break
    save.commit()
    return 1717, c.field(1, 0) + c.field(2, int(ms["map_id"])), 0


@_reward_transaction(1719)
def take_boss_reward(save, body, c, catalog):
    """1718/1719 TakeOpenworldBossRewardReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    boss_id = _first_int(req, 2, 0)
    cat = ow_catalog()
    state = save.reload()
    ms = _map_state(state, mid)
    bh = ms["boss_hunt"]
    rw_wire = b""
    bcfg = cat["bosses"].get(str(boss_id))
    if mid not in (1, 2) or boss_id not in bh["killed_boss_id_list"] or not bcfg or int(bcfg.get("kill_reward_id", 0)) <= 0:
        return 1719, c.field(1, 1), 1
    for b in bh.get("boss_list", ()):
        if int(b["boss_id"]) == boss_id and b["left_hp"] == 0 and not b.get("is_take_kill_reward"):
            b["is_take_kill_reward"] = True
            if bcfg and int(bcfg.get("kill_reward_id", 0)) > 0:
                rw_wire = _grant_catalog_reward(state, int(bcfg["kill_reward_id"]), catalog, c)
            break
    else:
        return 1719, c.field(1, 1), 1
    save.commit()
    out = bytearray(c.field(1, 0))
    out.extend(c.field(2, int(ms["map_id"])))
    out.extend(c.field(3, boss_id))
    if rw_wire:
        out.extend(c.field(4, rw_wire))
    return 1719, bytes(out), 0


def _hunt_result(state, mid):
    from modules29.battle_stage import R30_RULES
    rules = R30_RULES["maps"].get(str(mid))
    hunt = state.get("openworld", {}).get("maps", {}).get(str(mid), {}).get("boss_hunt")
    if not rules or not hunt:
        return None, None, None
    killed = set(hunt.get("killed_boss_id_list", ()))
    times = {b["boss_id"]: b.get("min_kill_time", 0) for b in hunt.get("boss_list", ())}
    phase = rules["phases"].get(str(hunt.get("phase_id")))
    if not phase or not all(b in killed and times.get(b, 0) > 0 for b in phase):
        return hunt, rules, None
    return hunt, rules, sum(times[b] for b in phase)


@_reward_transaction(1721)
def take_boss_rating_reward(save, body, c, catalog):
    """1720/1721 TakeOpenworldBossHuntRatingRewardReq/Rsp."""
    from modules29.battle_stage import R30_RULES
    req = c.decode(body)
    mid, rating = _first_int(req, 1, 0), _first_int(req, 2, 0)
    state = save.reload()
    hunt, rules, elapsed = _hunt_result(state, mid)
    def reply(rc, reward=b""):
        payload = c.field(1, rc) + c.field(2, mid) + c.field(3, rating)
        return 1721, payload + (c.field(4, reward) if reward else b""), rc
    if not rules or rating not in rules["ratings"]:
        return reply(4)
    if rating in hunt.get("have_take_rating_reward_list", ()):
        return reply(6)
    if elapsed is None:
        return reply(2)
    limit, reward_id = R30_RULES["ratings"][str(rating)]
    if elapsed > limit:
        return reply(5)
    reward = _grant_catalog_reward(state, reward_id, catalog, c)
    if not reward:
        return reply(3)
    hunt.setdefault("have_take_rating_reward_list", []).append(rating)
    save.commit()
    return reply(0, reward)


def get_boss_hunt_rank(save, body, c, catalog):
    """1725/1726 GetOpenworldBossHuntRankReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    state = save.reload()
    hunt, _, elapsed = _hunt_result(state, mid)
    if hunt is None:
        return 1726, c.field(1, 1) + c.field(2, mid), 1
    # A local-only leaderboard has a single participant after a completed phase.
    rank = c.field(1, int(bool(elapsed))) + c.field(2, int(bool(elapsed))) + c.field(4, elapsed or 0)
    if elapsed:
        from modules29.exboss import _encode_user_rank
        main = state["main"]
        rank += c.field(3, _encode_user_rank(c, state["uid"], elapsed, 1, main["nickname"],
                                             main.get("assistant_avatar_id", 0)))
    return 1726, c.field(1, 0) + c.field(2, mid) + c.field(3, rank), 0


def _reset_hunt(state, mid, boss_id):
    hunt = _quest_map(state, mid)["boss_hunt"]
    cfg = ow_catalog()["bosses"].get(str(boss_id))
    row = next((b for b in hunt["boss_list"] if b["boss_id"] == boss_id), None)
    if not cfg or not row:
        raise ValueError("unknown boss")
    killed = hunt["killed_boss_id_list"]
    if boss_id in killed and not row.get("is_take_kill_reward") and cfg["kill_reward_id"]:
        raise ValueError("claim kill reward first")
    hunt["killed_boss_id_list"] = [bid for bid in killed if bid != boss_id]
    row.update(left_hp=cfg["base_hp"], battle_time=0, min_kill_time=0,
               is_take_kill_reward=False, boss_killed_avatar_list=[])
    if hunt["cur_boss_id"] == boss_id:
        hunt["is_call_boss"] = False
    return row


@_reward_transaction(1729)
def reset_boss(save, body, c, catalog):
    """1728/1729 ResetOpenworldBossReq/Rsp."""
    req = c.decode(body)
    mid = _first_int(req, 1, 1)
    boss_id = _first_int(req, 2, 0)
    _reset_hunt(save.reload(), mid, boss_id)
    save.commit()
    return 1729, c.field(1, 0) + c.field(2, mid) + c.field(3, boss_id), 0


@_reward_transaction(595)
def reset_stage_boss(save, body, c, catalog):
    """594/595 ResetOpenworldStageBossReq/Rsp."""
    req = c.decode(body)
    boss_id = _first_int(req, 1, 0)
    # Legacy 594 only supplies a boss ID. Use the active map, never map 1
    # by default when no map is selected. OpenWorldBossLevelData.LevelAfterReset.
    state = save.reload()
    row = _reset_hunt(state, _ensure_ow(state)["active_map_id"], boss_id)
    if not row.get("stage_reset"):
        level = min(20, max(1, row.get("boss_level", 1)))
        row["boss_level"] = min(level, max(3, level - 3))
        row["stage_reset"] = True
    save.commit()
    return 595, c.field(1, 0) + c.field(2, boss_id) + c.field(3, row["boss_level"]), 0


# --- Schicksal HQ Mecha (天命机甲) ---

def _next_mecha_uid(state: dict) -> int:
    existing = [int(m.get("unique_id", 0) or 0) for m in state.get("mechas", ())]
    return max([90000, state.get('last_mecha_uid', 0), *existing]) + 1


@_reward_transaction(1644)
def make_mecha(save, body, c, catalog):
    """1643/1644 OpenworldMakeMechaReq/Rsp."""
    req = c.decode(body)
    paper_id = _first_int(req, 1)
    if req != {1:[paper_id]}:
        raise ValueError('invalid paper')
    cat = ow_catalog()
    pcfg = cat["mech_papers"].get(str(paper_id))
    state = save.reload()
    hq = _ensure_ow(state)['maps']['2']
    if not pcfg or hq['tech_level'] < pcfg['unlock_lv']:
        raise ValueError('locked paper')
    pool = [m for m in cat["mechs"] if mecha.RECIPES[m["id"]][0] in mecha.PAPER_FAMILIES[paper_id]]
    if not pool or not _consume_materials(state, pcfg["costs"]):
        return 1644, c.field(1, 1), 1
    chosen = random.choice(pool)
    uid = _next_mecha_uid(state)
    state['last_mecha_uid'] = uid
    state["mechas"].append({"unique_id": uid, "id": int(chosen["id"])})
    save.commit()
    return 1644, c.field(1, 0) + c.field(2, uid), 0


def get_mecha_team(save, body, c, catalog):
    """1623/1624 OpenworldGetMechaTeamReq/Rsp."""
    c.decode(body)
    state = save.reload()
    ow = _ensure_ow(state)
    out = bytearray(c.field(1, 0))
    for team in ow.get("mecha_teams", ()):
        t_bytes = bytearray()
        for mem in team.get("mecha_list", ()):
            t_bytes.extend(
                c.field(1, c.field(1, int(mem["pos"])) + c.field(2, int(mem["mecha_unique_id"])))
            )
        out.extend(c.field(2, bytes(t_bytes)))
    out.extend(c.field(3, int(ow.get("cur_mecha_team_index", 0))))
    return 1624, bytes(out), 0


@_reward_transaction(1622)
def set_mecha_team(save, body, c, catalog):
    """1621/1622 OpenworldSetMechaTeamReq/Rsp."""
    req = c.decode(body)
    team_index = _first_int(req, 1, 0)
    set_battle = _first_int(req, 3, 0)
    if (req.get(1, [0]) != [team_index] or not 0 <= team_index < 3
            or req.get(3, [0]) != [set_battle] or set_battle not in (0, 1)
            or len(req.get(2, ())) > 5):
        raise ValueError("invalid team")
    state = save.reload()
    ow = _ensure_ow(state)
    members = []
    slots, used = set(), set()
    for raw in req.get(2, ()):
        if not isinstance(raw, (bytes, bytearray)):
            raise ValueError("malformed member")
        d = c.decode(raw)
        pos, uid = _first_int(d, 1), _first_int(d, 2)
        if (d.get(1) != [pos] or d.get(2, [0]) != [uid]
                or pos not in range(1, 6) or pos in slots):
            raise ValueError("invalid team position")
        slots.add(pos)
        if not uid:
            continue
        if uid in used or not any(m["unique_id"] == uid for m in state["mechas"]):
            raise ValueError("unknown or duplicate mecha")
        used.add(uid)
        members.append({"pos": pos, "mecha_unique_id": uid})
    teams = ow["mecha_teams"]
    while len(teams) <= team_index:
        teams.append({"mecha_list": []})
    teams[team_index] = {"mecha_list": members}
    if set_battle:
        ow["cur_mecha_team_index"] = team_index
    save.commit()
    return 1622, c.field(1, 0), 0


@_reward_transaction(1651)
def set_mecha_port(save, body, c, catalog):
    """1650/1651 SetMechaPortReq/Rsp."""
    req = c.decode(body)
    slot = _first_int(req, 1)
    mecha_id = _first_int(req, 2, 0)
    if req.get(1)!=[slot] or slot not in (1,2,3,4,5) or req.get(2,[0])!=[mecha_id] or set(req)-{1,2}:
        raise ValueError('invalid port')
    state = save.reload()
    ow = _ensure_ow(state)
    ports = [p for p in ow.get("mecha_ports", ()) if int(p["slot"]) != slot]
    if mecha_id > 0:
        owned = mecha.instance(state, mecha_id)
        if not owned or not any(r['id']==owned['id'] and (slot!=3 or r['can_ride']) for r in ow_catalog()['mechs']):
            raise ValueError('unknown or non-rideable mecha')
        ports = [p for p in ports if mecha.instance(state, p['mecha_id']) != owned]
        ports.append({"slot": slot, "mecha_id": owned['unique_id']})
    ow["mecha_ports"] = sorted(ports, key=lambda p: int(p["slot"]))
    save.commit()
    return 1651, c.field(1, 0), 0


def get_mecha_defense(save, body, c, catalog):
    """1635/1636 GetOpenworldMechaDefenseReq/Rsp."""
    c.decode(body)
    ow = _read_world(save)
    md = ow["mecha_defense"]
    md_wire = (
        c.field(1, int(md.get("last_enter_time", 0)))
        + c.field(2, int(md.get("left_enter_times", 5)))
        + c.field(3, int(md.get("last_rating", 0)))
    )
    return 1636, c.field(1, 0) + c.field(2, md_wire), 0


@_reward_transaction(1626)
@_reward_transaction(1626)
def mecha_defense_begin(save, body, c, catalog):
    """1625/1626 OpenworldMechaDefenseBeginReq/Rsp."""
    c.decode(body)
    state = save.reload()
    ow = _ensure_ow(state)
    md = ow["mecha_defense"]
    if int(md.get("left_enter_times", 5)) <= 0:
        return 1626, c.field(1, 4), 4
    if md.get("reward_battle_active"):
        return 1626, c.field(1, 0) + c.field(2, 1), 0
    md["last_enter_time"] = int(time.time())
    md["reward_battle_active"] = True
    save.commit()
    return 1626, c.field(1, 0) + c.field(2, 1), 0


@_reward_transaction(1628)
def mecha_defense_end(save, body, c, catalog):
    """1627/1628 OpenworldMechaDefenseEndReq/Rsp."""
    req = c.decode(body)
    hard_level = _first_int(req, 2, 1)
    score = _first_int(req, 3, 0)
    cat = ow_catalog()
    state = save.reload()
    ow = _ensure_ow(state)
    md = ow["mecha_defense"]
    if not md.get("reward_battle_active"):
        return 1628, c.field(1, 2), 2
    status = _first_int(req, 1, 0)
    if status not in (1, 2, 3, 4):
        return 1628, c.field(1, 1), 1
    md["reward_battle_active"] = False
    if status != 1:
        save.commit()
        return 1628, c.field(1, 0), 0
    md["last_enter_time"] = int(time.time())
    md["left_enter_times"] = max(0, int(md.get("left_enter_times", 5)) - 1)
    # MechTDReward is keyed by rating Stage (1=SSS ... 5=B) and Difficulty.
    tiers = [(int(row["score"]), int(key.split(":")[0]), int(row["reward_id"]))
             for key, rows in cat["mech_td_rewards"].items()
             if key.split(":")[1] == str(hard_level)
             for row in rows if int(row["score"]) <= score]
    if not tiers:
        raise ValueError("missing mecha reward tier")
    _, rating, reward_id = max(tiers)
    md["best_rating"] = min(md.get("best_rating") or md.get("last_rating") or rating, rating)
    md["last_rating"] = rating
    rw_wire = _grant_catalog_reward(state, reward_id, catalog, c)
    save.commit()
    out = bytearray(c.field(1, 0))
    if rw_wire:
        out.extend(c.field(2, rw_wire))
    out.extend(c.field(3, rating))
    return 1628, bytes(out), 0


# =====================================================================
# 6. GM Integration (轮回切换 / 双图解锁 / 冒险等级 / 委托重置 / 进度重置)
# =====================================================================

def _stories_before_cycle(map_id: int, target_cycle: int) -> list[int]:
    """Return all story IDs that must be finished to cleanly enter target_cycle."""
    cat = ow_catalog()
    needed = set()
    # Map 2 (Schicksal HQ) requires story 308 (Sakura cycle 3 end) in OpenWorldMap
    if map_id == 2:
        for sid, scfg in cat["stories"].items():
            if int(scfg["map_id"]) == 1 and int(scfg["cycle"]) <= 3:
                needed.add(int(sid))
    for sid, scfg in cat["stories"].items():
        if int(scfg["map_id"]) == map_id and int(scfg["cycle"]) < target_cycle:
            needed.add(int(sid))
    return sorted(needed)


def _grant_starter_mechas(state: dict) -> None:
    """Ensure player owns a few rideable Schicksal HQ mechas if they have none."""
    if state.get("mechas"):
        return
    cat = ow_catalog()
    rideable = [m for m in cat.get("mechs", []) if int(m.get("can_ride", 0)) == 1]
    # Start with distinct variants by family, preferring the lowest rarity.
    families = {}
    for row in sorted(rideable, key=lambda r:(r['rarity'],r['id'])):
        families.setdefault(mecha.RECIPES[row['id']][0],row)
    picks = list(families.values())[:4]
    for idx, m in enumerate(picks, 1):
        state["mechas"].append({"unique_id": 90000 + idx, "id": int(m["id"])})


def gm_status(state: dict) -> dict:
    """Compact OpenWorld summary for GM UI."""
    ow = _ensure_ow(state)
    m1 = ow["maps"]["1"]
    m2 = ow["maps"]["2"]
    return {
        "active_map_id": int(ow.get("active_map_id", 1)),
        "map1_cycle": int(m1["cycle"]),
        "map1_quest_level": int(m1["quest_level"]),
        "map1_active_quests": len(m1.get("active_quests", ())),
        "map2_cycle": int(m2["cycle"]),
        "map2_quest_level": int(m2["quest_level"]),
        "map2_active_quests": len(m2.get("active_quests", ())),
        "finished_stories": len(ow.get("finish_story_ids", ())),
        "mecha_count": len(state.get("mechas", ())),
    }


def gm_apply(state: dict, option: str, value) -> dict:
    """Apply GM OpenWorld command (cycle switching, unlock all, quest level, reset)."""
    ow = _ensure_ow(state)
    cat = ow_catalog()

    if option == "ow_set_cycle":
        if not isinstance(value, dict):
            raise ValueError("ow_set_cycle requires {'map_id': 1|2, 'cycle': int}")
        mid = int(value.get("map_id", 1))
        cyc = int(value.get("cycle", 1))
        if mid not in MAP_CYCLES or cyc not in MAP_CYCLES[mid]:
            raise ValueError(f"invalid OpenWorld cycle {cyc} for map {mid}")
        if int(ow.get("active_map_id", 1)) != mid:
            raise ValueError("请先取消激活并在游戏内激活目标地图后再调整轮回")
        ms = ow["maps"][str(mid)]
        ms["cycle"] = cyc
        # Sync finished stories for this map: finish all earlier cycles, remove >= target cycle stories
        keep = [
            sid for sid in ow["finish_story_ids"]
            if int(cat["stories"].get(str(sid), {}).get("map_id", 0)) != mid
            or int(cat["stories"].get(str(sid), {}).get("cycle", 0)) < cyc
        ]
        keep_set = set(keep) | set(_stories_before_cycle(mid, cyc))
        ow["finish_story_ids"] = sorted(keep_set)
        ow["cur_stories"] = [
            r for r in ow["cur_stories"]
            if int(r["story_id"]) not in keep_set
        ]
        # Set finish reward tracker to previous cycle
        prev_cycles = [c_id for c_id in MAP_CYCLES[mid] if c_id < cyc]
        ms["has_take_finish_reward_cycle"] = prev_cycles[-1] if prev_cycles else 0
        if mid == 2:
            _sync_map2_prereq(ow, state)
        return gm_status(state)

    if option == "ow_open_map_select":
        _sync_map2_prereq(ow, state)
        _set_active_map(ow, 0)
        return gm_status(state)

    if option == "ow_unlock_all":
        all_skills = sorted(int(k) for k in cat["tech_skills"].keys())
        cur_active = int(ow.get("active_map_id", 1))
        for mid in (1, 2):
            ms = ow["maps"][str(mid)]
            last_cycle = MAP_CYCLES[mid][-1]
            ms["cycle"] = last_cycle
            ms["has_take_finish_reward_cycle"] = last_cycle
            ms["quest_level"] = 30
            ms["max_quest_level"] = 30
            ms["quest_is_open"] = True
            ms["refresh_left_times"] = 99
            ms["tech_level"] = 30 if mid == 1 else world_tech.MAX
            ms["tech_skill_point"] = 99
            ms["unlock_skill_list"] = list(all_skills if mid == 1 else world_tech.SKILLS)
            ms["stage_avatars"] = []
            ms["mecha_lost_hp"] = 0
            ms["mecha_lost_sp"] = 0
        _set_active_map(ow, cur_active)
        ow["finish_story_ids"] = sorted(int(k) for k in cat["stories"].keys())
        ow["cur_stories"] = []
        _grant_starter_mechas(state)
        return gm_status(state)

    if option == "ow_set_quest_level":
        if not isinstance(value, dict):
            raise ValueError("ow_set_quest_level requires {'map_id': 1|2, 'level': 1..30}")
        mid = int(value.get("map_id", 1))
        lv = max(1, min(30, int(value.get("level", 30))))
        if mid not in (1, 2):
            raise ValueError("invalid map_id")
        ms = ow["maps"][str(mid)]
        ms["quest_level"] = lv
        ms["max_quest_level"] = max(int(ms.get("max_quest_level", 1)), lv)
        if mid == 1:
            ms["tech_level"] = max(int(ms.get("tech_level", 1)), lv)
        return gm_status(state)

    if option == "ow_reset_quests":
        if value is True or value is None or type(value) is int and value == 0:
            mids = (1, 2)
        elif type(value) is int and value in (1, 2):
            mids = (value,)
        else:
            raise ValueError("invalid map_id")
        for mid in mids:
            ms = ow["maps"][str(mid)]
            # Refreshing offers must not erase either kind of earned reward.
            _remember_key_quests(ms)
            ms["active_quests"] = [q for q in ms["active_quests"] if q["status"] == QUEST_FINISH]
            _offers(ms, refresh=True)
            ms["refresh_left_times"] = 99
            ms["day_open_times"] = 0
            ms["stage_avatars"] = []
            ms["mecha_lost_hp"] = 0
            ms["mecha_lost_sp"] = 0
            ms["finished_events"] = []
        if len(mids) == 2:
            ow["cooks"] = {}
        if 2 in mids:
            ow["mecha_defense"]["left_enter_times"] = 5
        return gm_status(state)

    if option == "ow_reset_map":
        if type(value) is not int or value not in (1, 2):
            raise ValueError("invalid map_id")
        mid = value
        captain_lv = int(state.get("main", {}).get("level", 1) or 1)
        ow["maps"][str(mid)] = _default_map_state(mid, captain_lv)
        ow["finish_story_ids"] = [
            sid for sid in ow["finish_story_ids"]
            if int(cat["stories"].get(str(sid), {}).get("map_id", 0)) != mid
        ]
        ow["cur_stories"] = [
            r for r in ow["cur_stories"]
            if int(cat["stories"].get(str(r["story_id"]), {}).get("map_id", 0)) != mid
        ]
        if mid == 2:
            world_tech.initialize(ow["maps"]["2"])
        elif ow["active_map_id"] == 2 and not _unlocked(state, 2):
            _set_active_map(ow, 0)
            ow["maps"]["2"]["active_stage"] = None
        return gm_status(state)

    raise ValueError(f"unsupported OpenWorld GM option: {option}")
