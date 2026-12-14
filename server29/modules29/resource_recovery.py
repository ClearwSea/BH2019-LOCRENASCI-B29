"""Wall-clock recovery for stamina and skill points."""
import json
from pathlib import Path
from time import time


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PLAYER_LEVELS = {
    row["level"]: row for row in
    json.loads((FIXTURES / "player_level29.json").read_text(encoding="utf8"))["PlayerLevelData"]
}
MIN_PLAYER_LEVEL = min(PLAYER_LEVELS)
MAX_PLAYER_LEVEL = max(PLAYER_LEVELS)
CABIN_SKILL_POINT_NODES = {
    (row["X"], row["Y"]): row for row in
    json.loads((FIXTURES / "cabin_skill_point29.json").read_text(encoding="utf8"))["CabinTechTreeData"]
}
RECOVERABLE = ("stamina", "skill_point")
BASE_SKILL_POINT_LIMIT = 50
DEFAULT_RECOVERY_INTERVAL = 360


def clock():
    return int(time())


def stamina_limit(level):
    level = max(MIN_PLAYER_LEVEL, min(MAX_PLAYER_LEVEL, int(level or MIN_PLAYER_LEVEL)))
    return PLAYER_LEVELS[level]["stamina"]


def signed_coordinate(value):
    # The shared decoder returns unsigned varints, even for an int32 field.
    if 0xFFFFFFFF80000000 <= value <= 0xFFFFFFFFFFFFFFFF:
        return value - (1 << 64)
    if 0x80000000 <= value <= 0xFFFFFFFF:
        return value - (1 << 32)
    if -(1 << 31) <= value < (1 << 31):
        return value
    raise ValueError("invalid cabin coordinate")


def skill_point_limit(state):
    # Older saves and the editor store the base in main.skill_point_limit.
    base = int(state["main"].get("skill_point_limit", BASE_SKILL_POINT_LIMIT))
    island = state.get("island", {})
    cabin_level = int(island.get("cabin_levels", {}).get("4", 1))
    positions = {
        (signed_coordinate(tech["pos_x"]), signed_coordinate(tech["pos_y"]))
        for tech in island.get("cabin_techs", {}).get("4", ())
    }
    bonus = sum(
        row["Argument1"]
        for pos, row in CABIN_SKILL_POINT_NODES.items()
        if pos in positions and cabin_level >= row["UnlockLevel"]
    )
    return min(0xffffffff, base + bonus)


def recovery_intervals(state):
    config = state.get("local_config", {}).get("values", {})
    return {
        key: max(1, int(state["main"].get(key) or config.get(key) or DEFAULT_RECOVERY_INTERVAL))
        for key in (f"{resource}_recover_config_time" for resource in RECOVERABLE)
    }


def synchronize(state, now, *, recover=True):
    """Advance active clocks on read and align them to the new balances on write."""
    main = state["main"]
    old_deadlines = state.get("resource_recovery", {})
    deadlines = {}
    intervals = recovery_intervals(state)
    limits = {
        "stamina": stamina_limit(main.get("level")),
        "skill_point": skill_point_limit(state),
    }
    for resource, limit in limits.items():
        balance = int(main.get(resource, 0))
        if balance >= limit:
            continue
        interval = intervals[f"{resource}_recover_config_time"]
        deadline = old_deadlines.get(resource)
        if deadline is None:
            deadlines[resource] = now + interval
        elif recover and now >= deadline:
            elapsed_ticks = (now - deadline) // interval + 1
            main[resource] = min(limit, balance + elapsed_ticks)
            if main[resource] < limit:
                deadlines[resource] = deadline + elapsed_ticks * interval
        else:
            deadlines[resource] = deadline
    if deadlines == old_deadlines:
        return False
    if deadlines:
        state["resource_recovery"] = deadlines
    else:
        state.pop("resource_recovery", None)
    return True


def equipment_limit(state):
    """Legacy missing capacity is 2500. Only marked starter saves scale."""
    main = state["main"]
    configured = main.get("equipment_size_limit", 2500)
    if main.get("auto_equipment_limit") == configured:
        configured = 500 + (main["level"] - 1) * 2000 // 79
    return max(configured, len(state.get("weapons", ())) + len(state.get("stigmata", ())))


def sync_capacity(state):
    main = state["main"]
    current = equipment_limit(state)
    if main.get("auto_equipment_limit") == main.get("equipment_size_limit", 2500):
        main["auto_equipment_limit"] = current
    else:
        main.pop("auto_equipment_limit", None)
    main["equipment_size_limit"] = current


def project_main(state, now):
    main = dict(state["main"])
    intervals = recovery_intervals(state)
    main.update(intervals)
    main["equipment_size_limit"] = equipment_limit(state)
    main["skill_point_limit"] = skill_point_limit(state)
    deadlines = state.get("resource_recovery", {})
    for resource in RECOVERABLE:
        main.setdefault(resource, 0)
        deadline = deadlines.get(resource)
        interval = intervals[f"{resource}_recover_config_time"]
        main[f"{resource}_recover_left_time"] = (
            0 if deadline is None else min(interval, max(1, deadline - now))
        )
    return main


def grant_captain_exp(main, amount, *, earned=False):
    """Apply each newly reached level once, in the caller's transaction."""
    level = main["level"]
    exp = main.get("exp", 0) + amount
    coin = main.get("scoin", 0)
    stamina = main.get("stamina", 0)
    ceiling = max(PLAYER_LEVELS)
    while level < ceiling and exp >= PLAYER_LEVELS[level]["exp"]:
        exp -= PLAYER_LEVELS[level]["exp"]
        level += 1
        coin += PLAYER_LEVELS[level]["scBonus"]
        stamina += PLAYER_LEVELS[level]["staminaBonus"]
    accepted = amount
    if level == ceiling:
        ceiling_exp = PLAYER_LEVELS[level]["exp"]
        accepted = max(0, amount - max(0, exp - ceiling_exp))
        exp = min(exp, ceiling_exp)
    if not earned and coin > main.get("scoin_limit", 100_000_000):
        raise ValueError("level bonus overflow")
    coin = min(coin, max(main.get("scoin", 0), main.get("scoin_limit", 100_000_000)))
    if stamina > 0xffffffff:
        raise ValueError("level bonus overflow")
    main.update(level=level, exp=exp, scoin=coin, stamina=stamina)
    return accepted
