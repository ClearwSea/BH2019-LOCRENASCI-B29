"""Weekday / Material Activity, protocols & GM helpers."""
from pathlib import Path
import json
import time

from modules29 import local_modes

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "stage_weekday_catalog.json"
_WEEKDAY_CATALOG = None


def weekday_catalog() -> dict:
    """Lazily load the 2.9 Weekday / Material Activity catalog."""
    global _WEEKDAY_CATALOG
    if _WEEKDAY_CATALOG is None:
        _WEEKDAY_CATALOG = json.loads(_CATALOG_PATH.read_text(encoding="utf8"))
    return _WEEKDAY_CATALOG


def weekday_stage_config(stage_id: int):
    """Look up a Weekday / Material stage config by levelId."""
    return weekday_catalog()["stages"].get(str(int(stage_id)))


def activity_config(activity_id: int):
    """Look up a Weekday / Material activity config by activityId."""
    aid = int(activity_id)
    return next((a for a in weekday_catalog()["activities"] if int(a["activityId"]) == aid), None)


def _today_str(now=None) -> str:
    return local_modes.business_day(now or local_modes._now()).isoformat()


def _read_runtime(state: dict, now=None) -> dict:
    """Read-only view of today's weekday_training runtime (never mutates state)."""
    day = _today_str(now)
    rt = state.get("weekday_training")
    if isinstance(rt, dict) and rt.get("day") == day:
        return rt
    return {"day": day, "wins": {}, "exchanges": {}, "opened": {}}


def _mut_runtime(state: dict, now=None) -> dict:
    """Mutable today's weekday_training runtime (rolls over cleanly on a new business day)."""
    day = _today_str(now)
    rt = state.get("weekday_training")
    if not isinstance(rt, dict) or rt.get("day") != day:
        rt = {"day": day, "wins": {}, "exchanges": {}, "opened": {}}
        state["weekday_training"] = rt
    rt.setdefault("wins", {})
    rt.setdefault("exchanges", {})
    rt.setdefault("opened", {})
    return rt


def is_activity_open(state: dict, activity_id: int, now=None) -> bool:
    """Return True if the weekday activity is open today (by schedule, scoin open, or GM all-open)."""
    act = activity_config(activity_id)
    if act is None:
        return False
    if int(state.get("main", {}).get("level", 1)) < int(act["minPlayerLevel"]):
        return False
    if state.get("gm_weekday_all_open"):
        return True
    cur = now or local_modes._now()
    day = local_modes.business_day(cur)
    if day.isoweekday() in act["days"]:
        return True
    rt = _read_runtime(state, cur)
    return str(int(activity_id)) in rt.get("opened", {})


def can_enter_stage(state: dict, stage_cfg: dict, now=None) -> int:
    """Validate activity openness and daily enter limit for a weekday stage; returns 0 if allowed."""
    aid = int(stage_cfg.get("activityId", 0))
    act = activity_config(aid)
    if act is None:
        return 2
    if not is_activity_open(state, aid, now):
        return 2
    rt = _read_runtime(state, now)
    key = str(aid)
    wins = int(rt.get("wins", {}).get(key, 0))
    exchanges = int(rt.get("exchanges", {}).get(key, 0))
    limit = int(act["maxEnterTimes"]) + exchanges
    if limit > 0 and wins >= limit:
        return 7
    return 0


def record_clear(state: dict, stage_cfg: dict, now=None) -> None:
    """Increment today's clear counter for the activity owning stage_cfg."""
    if not stage_cfg.get("isWeekday"):
        return
    aid = int(stage_cfg.get("activityId", 0))
    if aid <= 0:
        return
    rt = _mut_runtime(state, now)
    key = str(aid)
    rt["wins"][key] = int(rt["wins"].get(key, 0)) + 1


def exchange_times(save, body, c, catalog):
    """259 ExchangeWeekDayActivityTimesReq -> 260 ExchangeWeekDayActivityTimesRsp."""
    req = c.decode(body)
    if set(req) - {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in req.values()):
        return 260, c.field(1, 2), 2
    aid = int(req.get(1, [0])[0])
    times = int(req.get(2, [1])[0])
    act = activity_config(aid)
    if act is None or times <= 0 or not act.get("activityCoinEnable"):
        return 260, c.field(1, 2), 2
    coin_id = int(act.get("activityCoinID", 7034))
    coin_cost = int(act.get("activityCoinCost", 0)) * times
    with save.lock:
        state = save.reload()
        now = local_modes._now()
        if not is_activity_open(state, aid, now):
            return 260, c.field(1, 2), 2
        if coin_cost > 0:
            mat = next((m for m in state.get("materials", []) if int(m.get("id", 0)) == coin_id), None)
            if mat is None or int(mat.get("num", 0)) < coin_cost:
                return 260, c.field(1, 3), 3
            # Keep the zero row for the client's incremental equipment merge.
            mat["num"] = int(mat["num"]) - coin_cost
        rt = _mut_runtime(state, now)
        key = str(aid)
        rt["exchanges"][key] = int(rt["exchanges"].get(key, 0)) + times
        save.commit()
    return 260, c.field(1, 0) + c.field(2, coin_cost), 0


def open_activity(save, body, c, catalog):
    """634 OpenWeekDayActivityReq -> 635 OpenWeekDayActivityRsp."""
    req = c.decode(body)
    aid = int(req.get(1, [0])[0])
    act = activity_config(aid)
    if act is None:
        return 635, c.field(1, 2), 2
    cost = int(act.get("openScoinCost", 3000))
    with save.lock:
        state = save.reload()
        if int(state["main"]["level"]) < int(act["minPlayerLevel"]):
            return 635, c.field(1, 2), 2
        if is_activity_open(state, aid):
            return 635, c.field(1, 0), 0
        if int(state["main"].get("scoin", 0)) < cost:
            return 635, c.field(1, 3), 3
        state["main"]["scoin"] = int(state["main"]["scoin"]) - cost
        rt = _mut_runtime(state)
        rt["opened"][str(aid)] = int(time.time())
        save.commit()
    return 635, c.field(1, 0), 0


def take_daily_compensation(save, body, c, catalog):
    """664 TakeDailyCompensationRewardReq -> 665 TakeDailyCompensationRewardRsp."""
    c.decode(body)
    # This is the inactive-captain benefit, not the weekday ticket refund.
    # No verified entitlement is supplied by 2.9 here. Never acknowledge a credit.
    return 665, c.field(1, 1), 1


def take_return_coin(save, body, c, catalog):
    """1219 TakeWeekDayActivityReturnCoinReq -> 1220 TakeWeekDayActivityReturnCoinRsp."""
    from modules29.presets_gm import ROWS
    c.decode(body)
    with save.lock:
        state = save.reload()
        pending = int(state.get("weekday_return_coin", 0))
        if pending <= 0:
            return 1220, c.field(1, 2), 2
        mats = state.setdefault("materials", [])
        mat = next((m for m in mats if int(m.get("id", 0)) == 7034), None)
        limit = ROWS["MaterialData"][7034]["quantityLimit"]
        claimed = min(pending, limit - (mat["num"] if mat else 0))
        if claimed <= 0:
            return 1220, c.field(1, 2), 2
        if mat is None:
            mats.append({"id": 7034, "num": claimed})
        else:
            mat["num"] += claimed
        state["weekday_return_coin"] = pending - claimed
        save.commit()
    return 1220, c.field(1, 0) + c.field(2, claimed), 0


# ---------------------------------------------------------------------------
# GM Helpers for Weekday / Material Activities
# ---------------------------------------------------------------------------

def gm_describe_weekday(state: dict, now=None) -> dict:
    """Summarize today's weekday/material activity openness & clear counts for the GM tab."""
    cur = now or local_modes._now()
    day = local_modes.business_day(cur)
    rt = _read_runtime(state, cur)
    all_open = bool(state.get("gm_weekday_all_open"))
    items = []
    open_count = total_wins = 0
    for act in weekday_catalog()["activities"]:
        aid = int(act["activityId"])
        key = str(aid)
        wins = int(rt.get("wins", {}).get(key, 0))
        exchanges = int(rt.get("exchanges", {}).get(key, 0))
        opened_scoin = key in rt.get("opened", {})
        is_open = is_activity_open(state, aid, cur)
        if is_open:
            open_count += 1
        total_wins += wins
        items.append({
            "id": aid,
            "name": act["name"],
            "days": act["days"],
            "is_open": is_open,
            "wins": wins,
            "max_times": int(act["maxEnterTimes"]),
            "exchanges": exchanges,
            "opened_by_scoin": opened_scoin,
        })
    return {
        "all_open": all_open,
        "day": day.isoformat(),
        "weekday": day.isoweekday(),
        "total_activities": len(items),
        "open_today_count": open_count,
        "total_wins_today": total_wins,
        "activities": items,
    }


def gm_set_all_open(state: dict, enabled: bool) -> dict:
    """Toggle all-day open override for weekday/material activities."""
    flag = bool(enabled)
    if flag:
        state["gm_weekday_all_open"] = True
    else:
        state.pop("gm_weekday_all_open", None)
    return {"all_open": flag}


def gm_reset_today(state: dict, now=None) -> dict:
    """Reset today's weekday/material clear & exchange counters."""
    rt = _mut_runtime(state, now)
    cleared_wins = sum(int(v) for v in rt.get("wins", {}).values())
    rt["wins"] = {}
    rt["exchanges"] = {}
    for stage in state.get("stages", ()):
        if "enter_times" in stage and weekday_stage_config(stage["id"]):
            stage["enter_times"] = 0
    return {"cleared_wins": cleared_wins, "day": rt["day"]}
