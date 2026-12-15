"""Persisted event schedules for the 19 offline Endless opponents."""

import hashlib
import heapq
import modules29.abyss_rules as rules
import math
import random

from modules29.abyss_rules import drop_id, grant_summit, initial_items


BOT_COUNT = 19
FIRST_BOT_UID = 900000000
LEADER_SECONDS = (60, 75, 90)

# Name, probability out of 100, login fraction of the target time, climb curve.
PERSONALITIES = (
    ("佛系", 25, 0.23, 0.85),
    ("普通", 30, 0.05, 1.00),
    ("保级", 15, 0.10, 1.60),
    ("冲榜", 15, 0.01, 1.90),
    ("复仇", 10, 0.35, 1.45),
    ("偷榜", 5, 0.72, 1.40),
)


def _seed(*parts):
    # Preserve the original runtime's opponent and nickname seeds.
    digest = hashlib.sha256(":".join(map(str, parts)).encode()).hexdigest()
    return int(digest[:12], 16)


def _personality(s, uid, index):
    roll = random.Random(_seed(s["begin"], s["group"], uid, index, "personality")).randrange(100)
    for name, weight, login_fraction, curve in PERSONALITIES:
        if roll < weight:
            return name, login_fraction, curve
        roll -= weight


def _schedule(s, goal, pace, login_fraction, curve, legacy):
    begin = s["begin"]
    target = (s["end"] - begin) * pace
    login = begin + math.ceil(target * login_fraction)
    floors = []
    for floor in range(1, goal + 1):
        fraction = floor / goal
        scheduled = target if floor == goal else target * (
            login_fraction + (1 - login_fraction) * fraction ** curve
        )
        if legacy:
            # Each floor remains at least as early as in the old linear projection.
            # This also keeps migration independent of the first query time.
            scheduled = min(scheduled, target * fraction)
        floors.append(begin + math.ceil(scheduled))
    return min(login, floors[0]) if floors else login, floors


def _clear(bot, floor, when, catalog, cap, begin):
    if floor not in bot["claimed_floors"]:
        item = str(drop_id(catalog, floor))
        bot["items"][item] = bot["items"].get(item, 0) + 1
        bot["claimed_floors"].append(floor)
    bot["floor_times"].append(when)
    bot["progress"] = floor
    bot["max_progress"] = max(bot["max_progress"], floor)
    seconds = bot["target_summit_seconds"]
    bot["progress_time"] = begin + seconds if floor == cap and seconds is not None else when
    if floor == cap:
        grant_summit(bot, when)


def _initialize(a, s, catalog, leaders, cap, legacy):
    pool = catalog.get("bot_names", [])
    seed_group = 7 if s["group"] == 35 else s["group"]
    name_rng = random.Random(_seed(a["uid"], s["begin"], seed_group, "names"))
    if len(pool) >= BOT_COUNT:
        names = name_rng.sample(pool, BOT_COUNT)
    else:
        names = [f"模拟舰长{index + 1:02d}" for index in range(BOT_COUNT)]
    special = LEADER_SECONDS if s["group"] == 35 else ()
    if special:
        names[:len(special)] = leaders

    bots = []
    for index, nickname in enumerate(names):
        rng = random.Random(_seed(s["begin"], seed_group, a["uid"], index))
        goal = rng.randint(min(4, cap), cap)
        pace = rng.uniform(0.35, 0.95)
        score_pace = rng.uniform(0.35, 0.95)
        personality, login_fraction, curve = _personality(s, a["uid"], index)
        # Late challengers reserve their push for the end of a fresh season.
        # Existing saves keep the legacy progress floor.
        finish = 0.9 + 0.1 * pace if personality == "偷榜" and not legacy else pace
        first_login, schedule = _schedule(s, goal, finish, login_fraction, curve, legacy)
        score = max(1, round(180 * score_pace))
        bot = dict(
            uid=FIRST_BOT_UID + index,
            nickname=nickname,
            avatar_id=101,
            progress=0,
            max_progress=0,
            progress_time=s["begin"],
            items=initial_items(catalog),
            claimed_floors=[],
            floor_times=[],
            personality=personality,
            goal=goal,
            pace=pace,
            status="waiting",
            first_login_time=first_login,
            last_login_time=0,
            floor_schedule=schedule,
            target_summit_seconds=score,
        )
        if index < len(special):
            bot.update(
                goal=cap,
                first_login_time=s["begin"],
                last_login_time=s["begin"],
                floor_schedule=[s["begin"]] * cap,
                target_summit_seconds=special[index],
                status="summit",
            )
            for floor in range(1, cap + 1):
                _clear(bot, floor, s["begin"], catalog, cap, s["begin"])
        bots.append(bot)
    return bots


def pinned(s, uid):
    return s['group'] == 35 and uid in (FIRST_BOT_UID, FIRST_BOT_UID + 1)


def pin_leaders(s, cap, best):
    if s["group"] != 35:
        return
    times = [b["progress_time"] for b in s["bots"][2:] if b["progress"] == cap]
    if best:
        times.append(s["begin"] + best)
    anchor = min(times, default=s["begin"] + LEADER_SECONDS[2])
    for index, bot in enumerate(s["bots"][:2]):
        bot.update(progress=cap, max_progress=cap, status="summit",
                   progress_time=anchor - (2 - index))


def advance(a, s, now, catalog, leaders, best=None):
    """Resolve arrivals in time order even if multiple floors elapsed offline."""
    cap = catalog["floors"]
    if not s.get("bots"):
        s["bots"] = _initialize(a, s, catalog, leaders, cap, legacy="bots" not in s)
    now = min(now, s["end"])
    queue = []

    def enqueue(bot):
        if "recover_at" in bot:
            if bot["recover_at"] <= now:
                heapq.heappush(queue, (bot["recover_at"], bot["uid"], bot))
            return
        index = bot["max_progress"]
        schedule = bot["floor_schedule"]
        if index < len(schedule) and schedule[index] <= now:
            heapq.heappush(queue, (schedule[index], bot["uid"], bot))

    for bot in s["bots"]:
        if now >= bot["first_login_time"]:
            bot["last_login_time"] = bot["first_login_time"]
            enqueue(bot)
    while queue:
        when, uid, bot = heapq.heappop(queue)
        if "recover_at" in bot:
            bot["progress"] += 1
            bot["progress_time"] = when
            bot["floor_times"].append(when)
            if bot["progress"] == bot["max_progress"]:
                del bot["recover_at"]
                if bot["progress"] == cap:
                    bot["progress_time"] = s["begin"] + bot["target_summit_seconds"]
                schedule = bot["floor_schedule"]
                for i in range(bot["max_progress"], len(schedule)):
                    schedule[i] = max(schedule[i], when + 180 * (i - bot["max_progress"] + 1))
            else:
                bot["recover_at"] = when + 180
            enqueue(bot)
            continue
        floor = bot["max_progress"] + 1
        if not bot.pop("pending_clear", False):
            trap = rules.take_trap(s, uid, floor, when)
            weak = any(e["item_id"] == rules.WEAKNESS and e["expire_time"] > when
                       for e in bot.get("effects", []))
            # Offline opponents have no native combat. Delay this and later
            # clears once, retaining the accepted entry across refreshes.
            delay = (15 if weak else 0) + (15 if trap else 0)
            if delay:
                schedule = bot["floor_schedule"]
                for i in range(floor - 1, len(schedule)):
                    schedule[i] += delay
                if floor == cap and bot["target_summit_seconds"]:
                    bot["target_summit_seconds"] += delay
                bot["pending_clear"] = True
                enqueue(bot)
                continue
        _clear(bot, floor, when, catalog, cap, s["begin"])
        bot.pop("effects", None)
        enqueue(bot)
    for bot in s["bots"]:
        if bot.get("effects") and bot["effects"][0]["expire_time"] <= now:
            bot.pop("effects")
        if now < bot["first_login_time"]:
            continue
        if bot["progress"] == cap:
            bot["status"] = "summit"
        elif bot["progress"] >= bot["goal"]:
            bot["status"] = "resting"
        else:
            bot["status"] = "climbing"
    pin_leaders(s, cap, best)


def effective_time(rt, now):
    if not rt.get("begin"):
        return now
    saved = rt.get("world_time", rt["begin"])
    if not rt["begin"] <= saved < rt["end"]:
        saved = rt["begin"]
    return max(now, saved)


def sample(rt, session, now):
    """Do not replay absences, GM queries or another login's heartbeats."""
    if now >= rt["end"] or now < rt["begin"]:
        return False
    last = rt.get("sample_at")
    if rt.get("sample_session") == session and last is not None:
        if now <= last:
            return False
        if now - last <= 120:
            rt["interaction_time"] = rt.get("interaction_time", 0) + now - last
    rt.update(sample_session=session, sample_at=now)
    return True


def reset(rt, fresh):
    for key in ("world_time", "sample_at", "sample_session", "interaction_time",
                "war_sequence", "decision_at", "retry_at", "turn", "safe_until", "incoming_times",
                "next_bomb_at", "heavy_sent", "summit_granted", "hidden_item",
                "hidden_until", "effects", "cooldowns", "bombs", "wars", "traps",
                "bombed_num", "burst_bomb_num", "bot_group", "bots"):
        rt.pop(key, None)
    if fresh:
        rt["bots"] = []
