"""Full Main Story (Ch.1~11, 628 stages) battle, drops, act rewards, and plot/trial handlers."""
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
import hashlib
import hmac
import json
import secrets
import time

R30_RULES = json.loads((Path(__file__).resolve().parents[1] / "fixtures/r30_catalog.json").read_text(encoding="utf8"))

# The pinned catalog has 92 unambiguous samples. Resolve the other five against
# JP AvatarSampleData by material ID. 110013 is explicitly 7 days (120302 is
# absent). 110081-84 have no localized duration. Use 3 days offline, matching
# 110095 / 1102013, the other card of this series with a translated title.
TRIAL_CARDS = {int(k): v for k, v in R30_RULES["cards"].items()}
for _mid, _avatar, _days in ((110013, 203, 7), (110081, 204, 3), (110082, 304, 3),
                              (110083, 404, 3), (110084, 504, 3)):
    _sample = R30_RULES["unresolved"][str(_mid)]["sample"]
    TRIAL_CARDS[_sample] = dict(material=_mid, avatar=_avatar, days=_days, minimum=0, maximum=80)
TRIAL_SAMPLES = {card["material"]: sample for sample, card in TRIAL_CARDS.items()}

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "stage_main_catalog.json"
_MAIN_CATALOG = None


def main_catalog() -> dict:
    """Lazily load the full 2.9 Main Story catalog (628 stages, 11 chapters, 147 act challenges)."""
    global _MAIN_CATALOG
    if _MAIN_CATALOG is None:
        catalog = json.loads(_CATALOG_PATH.read_text(encoding="utf8"))
        # Legacy normal acts have only two and four stages. Match the APK
        # thresholds, keeping reward IDs and claim indices stable.
        for key, limits in (("205:1", (3, 4, 6)), ("206:1", (6, 9, 12))):
            tiers = catalog["act_challenges"][key]["tiers"]
            if [t["num"] for t in tiers] != [9, 13, 18]:
                raise ValueError(f"Unexpected B29 act thresholds {key}")
            for tier, limit in zip(tiers, limits):
                tier["num"] = limit
        # Only 20703 / 30703 exist in these acts. Scale the two-stage template
        # to the three available medals, preserving the original reward indices.
        for key in ("702:2", "702:3"):
            tiers = catalog["act_challenges"][key]["tiers"]
            if [t["num"] for t in tiers] != [2, 4, 6]:
                raise ValueError(f"Unexpected B29 act thresholds {key}")
            for tier in tiers:
                tier["num"] //= 2
        _MAIN_CATALOG = catalog
    return _MAIN_CATALOG


def normalize_main_completion(state):
    """Repair old main-story clears without awarding drops or changing medals."""
    stages = main_catalog()["stages"]
    for saved in state.get("stages", ()):
        meta = stages.get(str(saved.get("id")))
        if not meta:
            continue
        complete = main_clear(saved, meta)
        if complete or "is_done" in saved:
            saved["is_done"] = complete
    finished = completed_chapters(state)
    if finished or "finished_chapter_list" in state:
        state["finished_chapter_list"] = finished


def chapter_one_floor(state, winning=0):
    """Offline first-clear XP floor. Keep tutorial 1-1..3 and all native gates."""
    from modules29.resource_recovery import PLAYER_LEVELS, grant_captain_exp
    main = state["main"]
    if main["level"] >= 7:
        return 0
    cleared = {r["id"] for r in state.get("stages", ()) if r.get("is_done") and r.get("progress") == 1}
    cleared.add(winning)
    count = next((i for i in range(15) if 10101+i not in cleared), 15)
    if count <= max(3, state.get("chapter_one_floor", 0)):
        return 0
    state["chapter_one_floor"] = count
    def total(level):
        return sum(PLAYER_LEVELS[i]["exp"] for i in range(1, level))
    # Interpolate between the original three wins and the chapter two gate.
    target = 18 + (total(7) - 18) * (count - 3) // 12
    gap = target - total(main["level"]) - main.get("exp", 0)
    return grant_captain_exp(main, gap, earned=True) if gap > 0 else 0


def _interpolate_exp(anchors):
    """Minimum cumulative captain EXP after n clears, between real level gates."""
    from modules29.resource_recovery import PLAYER_LEVELS
    points = [(n, sum(PLAYER_LEVELS[i]["exp"] for i in range(1, level)))
              for n, level in sorted(anchors.items())]
    targets = dict(points)
    for (start, previous), (count, total) in zip(points, points[1:]):
        for n in range(start + 1, count):
            targets[n] = previous + (total - previous) * (n - start) // (count - start)
    return targets


@lru_cache(maxsize=1)
def _story_curves():
    # Walk backwards from the highest normal gate. Chapter 8-11 entry points
    # and optional branches are intentionally not shortcuts to level 41.
    stages = main_catalog()["stages"]
    path = []
    sid = 10701
    while sid != 10115:
        if sid in path:
            raise ValueError("cyclic story route")
        path.append(sid)
        sid, = stages[str(sid)]["preLevelID"]
    path.reverse()
    anchors = {}
    for n, sid in enumerate(path):
        level = stages[str(sid)]["unlockPlayerLevel"]
        if not anchors or level > max(anchors.values()):
            anchors[n] = level
    normal = _interpolate_exp(anchors)
    ceiling = max(anchors.values())
    # Advance the two higher difficulties independently. A branch with a
    # medal requirement must never be mandatory for another level gate.
    curves = []
    for mode in (2, 3):
        levels = {r["levelId"]: r["unlockPlayerLevel"] for r in stages.values()
                  if r["difficulty"] == mode and not r["unlockStarNum"]}
        gates = {sum(lv < gate for lv in levels.values()): gate
                 for gate in sorted(set(levels.values())) if gate > ceiling}
        # Begin the ramp at the last level band below the normal ceiling.
        lower = max(lv for lv in levels.values() if lv <= ceiling)
        gates[sum(lv < lower for lv in levels.values())] = ceiling
        curves.append((frozenset(levels), _interpolate_exp(gates)))
    return tuple(path[:-1]), normal, curves


def story_exp_floor(state, winning=0):
    """Offline catch-up. Claims, previous bonuses and ordinary EXP count toward one floor."""
    from modules29.resource_recovery import PLAYER_LEVELS, grant_captain_exp
    main = state["main"]
    stages = main_catalog()["stages"]
    done = {r["id"] for r in state.get("stages", ())
            if str(r["id"]) in stages and main_clear(r, stages[str(r["id"])])}
    done.add(winning)
    path, normal, curves = _story_curves()
    target = 0
    if 10115 in done:
        count = next((i for i, sid in enumerate(path) if sid not in done), len(path))
        if count:
            target = normal[count]
    for ids, targets in curves:
        count = len(ids.intersection(done))
        target = max(target, targets.get(min(count, max(targets)), 0))
    gap = target - sum(PLAYER_LEVELS[i]["exp"] for i in range(1, main["level"])) - main.get("exp", 0)
    return grant_captain_exp(main, gap, earned=True) if gap > 0 else 0


def _first_clear_rates(row):
    """Combat training and coin multipliers. Do not change client report limits."""
    if row["difficulty"] == 2:
        return 4, 2
    if row["difficulty"] == 3:
        return 6, 2
    # Chapters 2-4 have little or no guaranteed character EXP material.
    return {1: (1, 1), 2: (5, 1), 3: (8, 2), 4: (8, 2)}.get(row["chapterId"], (5, 2))


def limited_story(stage_id):
    row = main_catalog()["stages"].get(str(stage_id))
    return row and row["difficulty"] in (2, 3) and 0 < row["enterTimes"] < 99


def _daily_limit(row):
    # Most weekday stages share an activity pool. Two also list a per-stage cap.
    if row and (row.get("isChallenge") or limited_story(row["levelId"])
                or (row.get("isWeekday") and 0 < row["enterTimes"] < 99)):
        return int(row["enterTimes"])
    return 0


def rollover_attempts(state, *, entering=False):
    """No date on old saves. Keep spent attempts until the next observed business day."""
    from modules29.daily import business_date
    today = business_date().isoformat()
    previous = state.get("stage_daily_runtime", {}).get("day", "")
    if previous >= today:
        return False
    fields = ("enter_times", "reset_times", "assist_enter_times")
    spent = [r for r in state["stages"] if any(r.get(k) for k in fields)
             and _daily_limit(stage_config(r["id"]))]
    if not (spent or previous or entering):
        return False
    if previous:
        for stage in spent:
            for field in fields:
                if field in stage:
                    stage[field] = 0
    state.setdefault("stage_daily_runtime", {})["day"] = today
    return True


def stage_config(stage_id: int, catalog=None):
    """Look up a Main Story or Chronicles / Extra Story stage config by levelId."""
    row = main_catalog()["stages"].get(str(int(stage_id)))
    if row is not None:
        return row
    from modules29 import extra_story, weekday_activity
    extra = extra_story.extra_stage_config(stage_id)
    if extra is not None:
        return extra
    wd = weekday_activity.weekday_stage_config(stage_id)
    if wd is not None:
        return wd
    if catalog is not None:
        for r in catalog.get("records", {}).get("StageData_Main", ()):
            if int(r.get("levelId", 0)) == int(stage_id):
                return r
    return None


def settlement_stage(catalog):
    """Legacy helper returning 1-1 for backward compatibility."""
    row, = catalog["records"]["StageData_Main"]
    return row


def _classify_item(item_id: int):
    """Classify a numeric item_id into (kind, id) or None if unknown."""
    from modules29 import presets_gm
    from modules29.shop_supply import FRAGMENTS, AVATARS

    if item_id in presets_gm.ROWS["MaterialData"]:
        return "material"
    if item_id in presets_gm.ROWS["WeaponData"]:
        return "weapon"
    if item_id in presets_gm.ROWS["StigmataData"]:
        return "stigmata"
    if item_id in FRAGMENTS:
        return "avatar_fragment"
    if item_id in AVATARS:
        return "avatar_card"
    return None


def _training_drops(stage_id, display, plan, first_clear):
    """Offline quantities for listed hard/nightmare farming routes only.

    Include each guarantee in the entry plan so combat, sweeps and the
    settlement validator agree. Never multiply a stage's separate bonus rows.
    """
    row = main_catalog()["stages"].get(str(stage_id))
    if not row or row["difficulty"] not in (2, 3):
        return plan
    nightmare = row["difficulty"] == 3
    for iid in dict.fromkeys(display):
        kind = _classify_item(iid)
        if kind == "avatar_fragment":
            # 302 is the base for 311. Two hard stages plus the seven
            # existing act shards cover the 30-shard unlock before nightmare.
            amount = 12 if iid == 10302 and not nightmare else (5 if nightmare else 3)
            repeat = 2 if nightmare else 1
        elif kind != "material":
            continue
        elif iid == 9004:
            amount, repeat = (18, 6) if nightmare else (12, 4)
        elif iid == 9003:
            amount, repeat = (6, 3) if nightmare else (4, 2)
        elif iid in (4004, 4008, 4012):
            amount, repeat = 1, 0
        elif 5005 <= iid <= 5024:
            amount, repeat = (4 if nightmare else 3), 1
        elif 1003 <= iid <= 1008:
            amount, repeat = (4 if nightmare else 3) + int(iid >= 1006), 2
        else:
            continue
        if first_clear:
            base = next((d for d in plan if d["item_id"] == iid), None)
            if base:
                if 1003 <= iid <= 1008:
                    base["num"] *= amount
                else:
                    base["num"] = max(base["num"], amount)
                continue
        else:
            amount = repeat
        if amount:
            plan.append(dict(item_id=iid, level=1, num=amount, is_stage_clear_drop=1))
    return plan


def _display_items(row):
    # A zero in the archive means no item. Sending it in 61 creates an
    # unresolvable icon. Keep the stage itself and all real drops in order.
    regular, first = row
    return ([iid for iid in regular or () if iid > 0],
            [item for item in first or () if item[0] > 0])


def _build_drop_plan(stage_id: int, first_clear: bool, catalog, *, main_story=False) -> list[dict]:
    """Use the verified display tables for first-clear quantities and repeat candidates."""
    rows = catalog.get("stage_drop_display", {})
    if stage_id not in rows:
        return []
    display, first_display = _display_items(rows[stage_id])
    plan = []
    seen = set()
    if first_clear and first_display:
        for item_id, level, quantity in first_display:
            iid, lv, qty = int(item_id), int(level), max(1, int(quantity))
            if _classify_item(iid) is None:
                continue
            plan.append({
                "item_id": iid,
                "level": lv,
                "num": qty,
                "is_stage_clear_drop": 1,
            })
            seen.add(iid)
    if main_story:
        if not first_clear:
            plan = _draw_main_story_repeat(display)
        return _training_drops(stage_id, display, plan, first_clear)

    # Other stage types retain their existing two-item plan.
    reg_added = 0
    for item_id in display or ():
        iid = int(item_id)
        if iid in seen or _classify_item(iid) is None:
            continue
        plan.append({
            "item_id": iid,
            "level": 1,
            "num": 1,
            "is_stage_clear_drop": 0,
        })
        seen.add(iid)
        reg_added += 1
        if reg_added >= 2:
            break
    return plan


def _draw_main_story_repeat(display) -> list[dict]:
    """Offline repeat and expedition draw: 74% materials/shards, 1% gear,
    25% empty. Missing categories stay empty. Never invent unlisted items.
    """
    candidates = {"material": [], "equipment": []}
    for item_id in dict.fromkeys(display):
        kind = _classify_item(item_id)
        if kind in ("material", "avatar_fragment"):
            candidates["material"].append(item_id)
        elif kind in ("weapon", "stigmata"):
            candidates["equipment"].append(item_id)
    roll = secrets.randbelow(100)
    choices = candidates["material"] if roll < 74 else candidates["equipment"] if roll == 74 else ()
    if not choices:
        return []
    return [{"item_id": choices[secrets.randbelow(len(choices))], "level": 1,
             "num": 1, "is_stage_clear_drop": 0}]


def _encode_drop_item(item: dict, c) -> bytes:
    """Encode proto.DropItem (1=item_id, 2=level, 3=num, 12=is_stage_clear_drop)."""
    out = (
        c.field(1, int(item["item_id"]))
        + c.field(2, max(1, int(item.get("level", 1))))
        + c.field(3, max(1, int(item.get("num", 1))))
    )
    if item.get("is_stage_clear_drop"):
        out += c.field(12, 1)
    return out


def _reported_drops(values, c, *, strict=False) -> list[dict]:
    drops = []
    for raw_drop in values.get(7, ()):
        if not isinstance(raw_drop, bytes):
            if strict:
                raise ValueError("invalid drop wire type")
            continue
        fields = c.decode(raw_drop)
        if strict and any(tag in fields and len(fields[tag]) != 1 for tag in (1, 2, 3)):
            raise ValueError("repeated scalar in drop")
        drops.append({
            "item_id": fields.get(1, [0])[0],
            "level": fields.get(2, [1])[0],
            "num": fields.get(3, [1])[0],
        })
    return drops


def _drop_totals(drops) -> dict:
    totals = {}
    for item in drops:
        identity, level, quantity = item["item_id"], item["level"], item["num"]
        if any(type(value) is not int or not 1 <= value <= 0xffffffff
               for value in (identity, level, quantity)):
            raise ValueError("invalid drop")
        key = (identity, level)
        totals[key] = totals.get(key, 0) + quantity
    return totals


def _planned_drop_settlement(active, reported, *, won) -> list[dict]:
    planned = [{**item, "level": max(1, item["level"])} for item in active["drop_plan"]]
    planned_totals = _drop_totals(planned)
    picked_up = _drop_totals(reported)
    if any(count > planned_totals.get(key, 0) for key, count in picked_up.items()):
        raise ValueError("reported drop exceeds battle plan")
    if not won:
        return []
    # First-clear drops are guaranteed. A reported pickup is already part of
    # that award. Old active plans can also contain optional regular pickups.
    for key, count in _drop_totals(item for item in planned if item.get("is_stage_clear_drop")).items():
        picked_up[key] = max(picked_up.get(key, 0), count)
    return [{"item_id": identity, "level": level, "num": count}
            for (identity, level), count in picked_up.items()]


def _credit_drops(state: dict, drops: list[dict], catalog, c, *, honor_level=False) -> None:
    """Keep the receipt consistent with the amounts actually delivered."""
    items = []
    for d in drops:
        iid = int(d.get("item_id", 0))
        num = int(d.get("num", 0))
        kind = _classify_item(iid)
        if iid <= 0 or num <= 0 or kind is None:
            raise ValueError("invalid drop")
        item = {"kind": kind, "id": iid, "count": num}
        if honor_level and kind in ("weapon", "stigmata"):
            item["level"] = d["level"]
        items.append(item)
    if items:
        from modules29.daily import apply_timed_reward
        wire = apply_timed_reward(state, {"items": items}, catalog, c)
        actual = iter(c.decode(r) for r in c.decode(wire).get(7, ()))
        entry = next(actual, None)
        delivered = []
        for drop in drops:
            if entry and entry[1][0] == drop['item_id']:
                delivered.append(dict(drop, num=entry[3][0]))
                entry = next(actual, None)
        drops[:] = delivered


def _add_exp(target: dict, amount: int, table: list[dict], limit: int) -> None:
    if amount <= 0:
        return
    levels = {r["level"]: r for r in table}
    target["exp"] = int(target.get("exp", 0)) + amount
    while target["level"] < limit and target["exp"] >= levels[target["level"]]["exp"]:
        target["exp"] -= levels[target["level"]]["exp"]
        target["level"] += 1
    if target["level"] == limit:
        target["exp"] = min(target["exp"], levels[limit]["exp"])


# JP UnlockUIData references missions 11001 and 12001. The normal chapter
# unlock for hard is mission 10041. Nightmare needs both hard branches.
MODE_GATES = {2: (10205, 10206), 3: (20101, 20220)}


def main_clear(saved, meta):
    progress = saved.get("progress", 0)
    return type(progress) is int and progress == meta["maxProgress"] and progress > 0


class MainProgress:
    """Resolve stage visibility, battle access and medal credit from the same save."""
    def __init__(self, state):
        self.level = state["main"]["level"]
        self.cleared = set()
        self.medals = {}
        self.stars = {}
        self.modes = {1}
        stages = main_catalog()["stages"]
        for saved in state.get("stages", ()):
            sid = saved["id"]
            row = stages.get(str(sid))
            if row is None or not main_clear(saved, row):
                continue
            self.cleared.add(sid)
            self.modes.add(row["difficulty"])
            self.medals.setdefault(sid, set()).update(
                i for i in saved.get("challenge_index_list", ())
                if type(i) is int and 0 <= i < row["challengeCount"])
        for sid, medals in self.medals.items():
            row = stages[str(sid)]
            key = (row["chapterId"], row["difficulty"])
            self.stars[key] = self.stars.get(key, 0) + len(medals)

        # UnlockUIData 3/4 require the opening mission in Doing or later.
        # Hard also needs the normal 2-6 mission gate, beyond 20101's 2-5 edge.
        claims = state.get("mission_claims", ())
        for mode, prerequisites in MODE_GATES.items():
            if all(sid in self.cleared for sid in prerequisites):
                self.modes.add(mode)
        if 10041 in claims or 11001 in claims:
            self.modes.add(2)
        if 12001 in claims:
            self.modes.add(3)

    def allows(self, row):
        if self.level < row["unlockPlayerLevel"]:
            return False
        # Keep established legacy clears replayable without inventing earlier wins.
        if row["levelId"] in self.cleared:
            return True
        key = (row["chapterId"], row["difficulty"])
        return (row["difficulty"] in self.modes
                and all(p in self.cleared for p in row["preLevelID"])
                and self.stars.get(key, 0) >= row["unlockStarNum"])

    def act_stars(self, act, difficulty):
        stages = main_catalog()["stages"]
        return sum(len(medals) for sid, medals in self.medals.items()
                   if stages[str(sid)]["actId"] == act and stages[str(sid)]["difficulty"] == difficulty)


def completed_chapters(state: dict) -> list[int]:
    """Only normal chapter endpoints count. Retain unrelated chapter markers."""
    cat = main_catalog()
    endpoints = {r["chapterMaxLevelID"]: r["chapterId"] for r in cat["chapters"]}
    done = set(state.get("finished_chapter_list", ())).difference(endpoints.values())
    for saved in state.get("stages", ()):
        sid = saved["id"]
        if sid in endpoints and main_clear(saved, cat["stages"][str(sid)]):
            done.add(endpoints[sid])
    return sorted(done)


def project_main_stages(state: dict, progress=None) -> list[dict]:
    """Project only new rows. Existing rows are filtered by the same access rules."""
    progress = progress or MainProgress(state)
    existing = {r["id"] for r in state.get("stages", ())}
    return [{"id": row["levelId"], "progress": 0}
            for row in main_catalog()["stages"].values()
            if row["levelId"] not in existing and progress.allows(row)]


def drop_display(save, body, c, catalog):
    from modules29 import battle_lab29

    req = c.decode(body)
    ids = c.numeric_list(req, 1)
    rows = catalog["stage_drop_display"]
    lab_id = battle_lab29.stage_id(catalog)
    if any(i not in rows and i != lab_id for i in ids):
        return 61, c.field(1, 2), 2
    result = bytearray(c.field(1, 0))
    for stage_id in ids:
        if stage_id == lab_id and stage_id not in rows:
            result.extend(c.field(2, c.field(1, stage_id)))
            continue
        display, first_display = _display_items(rows[stage_id])
        nested = c.field(1, stage_id)
        nested += b"".join(c.field(2, item_id) for item_id in display)
        nested += b"".join(c.field(3, item_id) for item_id, _, _ in first_display)
        for item_id, level, quantity in first_display:
            item = c.field(1, item_id) + c.field(2, level) + c.field(3, quantity)
            nested += c.field(10, item)
        result.extend(c.field(2, nested))
    return 61, bytes(result), 0


# AvatarTrialData.ID -> avatarID for the 32 presets referenced by the
# 2.9 main story. The original Supplements contain LevelTrialData IDs only.
STORY_TRIAL_AVATARS = {
    1160: 101, 1161: 103, 1162: 402, 1163: 602, 1201: 402, 1202: 602,
    1203: 201, 1205: 501, 1273: 101, 1278: 101, 1281: 501, 1315: 412,
    1316: 501, 1318: 201, 1319: 302, 1320: 113, 1321: 703, 1322: 402,
    1323: 602, 1333: 602, 1334: 502, 1335: 402, 1336: 411, 1358: 702,
    1359: 501, 1360: 203, 1361: 311, 1362: 502, 1363: 302, 1398: 501,
    1399: 203, 1400: 301,
}


def _story_roster(row, ids, trial_ids):
    """The JP 190 client sends preset avatar IDs in the regular three slots."""
    trial = row.get("trial")
    if not isinstance(trial, dict):
        return ids, trial_ids
    # Resolve only this stage's presets, even when the player also owns
    # that suit. Only the remaining personal slots earn avatar experience.
    required = set(trial["avatarList"])
    preset = {trial_suit(i): i for i in required}
    personal = [i for i in ids if i not in preset]
    samples = [preset[i] for i in ids if i in preset] + trial_ids
    extra_slots = len(personal) + len(samples) - len(required)
    if not required.issubset(samples) or extra_slots > trial["allowedPlayerAvatar"]:
        return None
    if row.get("lineId"):
        # Fixed Chronicle lineups can mix field 2 and field 5 on retry.
        samples = list(trial["avatarList"])
    return personal, samples


def begin(save, body, c, catalog):
    """43 StageBeginReq -> 44 StageBeginRsp for all 628 Main Story stages (+ battle_lab29)."""
    from modules29 import battle_lab29, friends, extra_story

    req = c.decode(body)
    slots = c.numeric_list(req, 2)
    ids = [i for i in slots if i]
    trial_ids = [i for i in c.numeric_list(req, 5) if i]
    if len(req.get(1, ())) != 1 or type(req[1][0]) is not int:
        return 44, c.field(1, 2), 2
    stage_id = req[1][0]
    assistant_uid = req.get(3, [0])[0]

    if stage_id == battle_lab29.stage_id(catalog):
        return battle_lab29.begin(save, body, c, catalog)

    row = stage_config(stage_id, catalog)
    if row is not None:
        roster = _story_roster(row, ids, trial_ids)
        if roster is None:
            return 44, c.field(1, 5), 5
        ids, trial_ids = roster
    with save.lock:
        state = save.reload()
        if row is None:
            rc = 2
        elif req.get(4, [0])[0]:
            rc = 22
        elif assistant_uid and assistant_uid not in friends.assistant_uids():
            rc = 5
        elif len(ids) + len(trial_ids) == 0 or len(ids) + len(trial_ids) > 3:
            rc = 5
        elif not set(ids).issubset(a["id"] for a in state["avatars"] if a.get("star")):
            rc = 5
        elif not _valid_roster(state, row, ids, trial_ids):
            rc = 5
        elif state["main"]["level"] < row["unlockPlayerLevel"]:
            rc = 3
        elif str(stage_id) in main_catalog()["stages"] and not MainProgress(state).allows(row):
            rc = 2
        elif extra_story.extra_stage_config(stage_id) and stage_id not in extra_story.eligible_stage_ids(state):
            rc = 2
        elif row.get("isChallenge") and not extra_story.fits_area(state, row, ids):
            rc = 5
        else:
            if _daily_limit(row) and rollover_attempts(state):
                save.commit()
            runtime = state.setdefault("stage_runtime", {})
            active = runtime.get("active")
            fingerprint = hashlib.sha256(body).hexdigest()
            # Reconnects may omit the original assistant and empty slots, or
            # send a preset via its sample ID. Keep the original drops and fee.
            same_team = (active and active.get("stage_id") == stage_id
                         and active.get("avatar_ids") == ids and active.get("trial_ids") == trial_ids
                         and (3 not in req or active.get("assistant_uid", 0) == assistant_uid)
                         and not set(req) - {1, 2, 3, 4, 5})
            if active and (active.get("fingerprint") == fingerprint or same_team):
                save.interrupted_stage = None
                return 44, bytes.fromhex(active["begin_response"]), 0
            if active and (active.get("kind") == "battle_lab29" or not save.interrupted_stage
                           or active.get("begin_response") != save.interrupted_stage):
                return 44, c.field(1, 1), 1
            stage_row = next((x for x in state["stages"] if x["id"] == stage_id), None)
            enter_times = int(stage_row.get("enter_times", 0)) if stage_row else 0
            max_enter = int(row.get("enterTimes", 99))
            wd_rc = 0
            if row.get("isWeekday"):
                from modules29 import weekday_activity
                wd_rc = weekday_activity.can_enter_stage(state, row)
            if wd_rc != 0:
                rc = wd_rc
            elif state["main"]["stamina"] < row["staminaCost"]:
                rc = 4
            elif max_enter > 0 and enter_times >= max_enter:
                rc = 7
            else:
                progress = int(stage_row.get("progress", 0)) if stage_row else 0
                first_clear = progress < int(row.get("maxProgress", 1))
                drop_plan = _build_drop_plan(
                    stage_id, first_clear, catalog, main_story=str(stage_id) in main_catalog()["stages"]
                )
                key = secrets.token_hex(16)
                drops_wire = b"".join(c.field(4, _encode_drop_item(d, c)) for d in drop_plan)
                reply = (
                    c.field(1, 0)
                    + c.field(2, stage_id)
                    + c.field(3, progress)
                    + drops_wire
                    + c.field(5, 0)
                    + c.field(6, key)
                    + c.field(7, 0)
                )
                runtime["active"] = {
                    "stage_id": stage_id,
                    "avatar_ids": ids,
                    "trial_ids": trial_ids,
                    "sign_key": key,
                    "fingerprint": fingerprint,
                    "begin_response": reply.hex(),
                    "drop_plan": drop_plan,
                    "assistant_uid": assistant_uid,
                    "first_clear": first_clear,
                }
                if row.get("isChallenge"):
                    runtime["active"]["challenge_equipment"] = extra_story.challenge_equipment(state, ids)
                save.commit()
                save.interrupted_stage = None
                return 44, reply, 0
    return 44, c.field(1, rc), rc


def _weekend_score_reward(row, amount):
    """Accept only reachable New Weekday06 scores above the legacy pickup cap."""
    rank = row["levelId"] - 101600
    if row.get("activityId") != 1301 or not 1 <= rank <= 4 or row.get("scoinReward"):
        return False
    # hardLevel = 15 * rank. The client reports the final amount, not the
    # score or bonus flag. 40 small, 8 medium and 2 large pickups give
    # 6, 36 and 120 points each, or 1.5x all three for a lucky avatar level.
    score, remainder = divmod(amount - 13500 * rank, 45)
    return remainder == 0 and (0 <= score <= 768 and score % 6 == 0
                               or 0 <= score <= 1152 and score % 9 == 0)


def end(save, body, c, catalog):
    """45 StageEndReq -> 46 StageEndRsp for all 628 Main Story stages (+ battle_lab29)."""
    from modules29 import battle_lab29

    lab_reply = battle_lab29.end(save, body, c, catalog)
    if lab_reply is not None:
        return lab_reply

    req = c.decode(body)
    if (
        len(req.get(1, [])) != 1
        or len(req.get(2, [])) != 1
        or not isinstance(req[1][0], bytes)
        or not isinstance(req[2][0], bytes)
    ):
        return 46, c.field(1, 2), 2
    payload, sign = req[1][0], req[2][0]
    digest = hashlib.sha256(payload + b"\0" + sign).hexdigest()

    with save.lock:
        state = save.reload()
        runtime = state.get("stage_runtime", {})
        for receipt in runtime.get("settlements", []):
            if receipt["digest"] == digest:
                return 46, bytes.fromhex(receipt["response"]), 0
        active = runtime.get("active")
        if not active:
            return 46, c.field(1, 2), 2
        expected = hashlib.sha256(
            payload + active["sign_key"].encode("ascii") + b"A0SL8WDU2DS"
        ).hexdigest().encode("ascii")
        if not hmac.compare_digest(sign, expected):
            return 46, c.field(1, 2), 2

        values = c.decode(payload)
        row = stage_config(active["stage_id"], catalog)
        if row is None:
            return 46, c.field(1, 2), 2
        if (values.get(1) != [active["stage_id"]] or len(values.get(2, ())) != 1
                or values[2][0] not in (1, 2, 3, 4)):
            return 46, c.field(1, 2), 2
        for tag in (4, 5):
            if tag in values and (len(values[tag]) != 1 or type(values[tag][0]) is not int
                                  or not 0 <= values[tag][0] <= 0xffffffff):
                return 46, c.field(1, 3), 3
        max_avatar_exp = int(row.get("maxAvatarExpReward", 0))
        # 1-6 (46/26) and twelve Chronicles challenges (75/50) have a
        # fixed reward above the raw cap. Only that exact value is extra.
        if (active["stage_id"] == 10106 or row.get("isChallenge")) and values.get(4) == [row["avatarExpReward"]]:
            max_avatar_exp = max(max_avatar_exp, row["avatarExpReward"])
        max_scoin = int(row.get("maxScoinReward", 0))
        reported_scoin = values.get(5, [0])[0]
        if (max_avatar_exp > 0 and values.get(4, [0])[0] > max_avatar_exp) or (
            max_scoin > 0 and reported_scoin > max_scoin and not _weekend_score_reward(row, reported_scoin)
        ):
            return 46, c.field(1, 3), 3

        challenge_count = int(row.get("challengeCount", len(row.get("challengeList", ()))))
        challenges = c.numeric_list(values, 6)
        if len(challenges) != len(set(challenges)) or any(i >= challenge_count for i in challenges):
            return 46, c.field(1, 4), 4

        stamina_cost = int(row.get("staminaCost", 0))
        status = values[2][0]
        main_story = str(active["stage_id"]) in main_catalog()["stages"]
        planned_drops = main_story or bool(row.get("lineId")) or bool(row.get("isWeekday"))
        first_story_win = False
        stamina_refund = 0
        if main_story and status == 1:
            progress = MainProgress(state)
            if not progress.allows(row):
                return 46, c.field(1, 2), 2
            first_story_win = row["levelId"] not in progress.cleared
            if first_story_win != active.get("first_clear", first_story_win):
                return 46, c.field(1, 2), 2
        if planned_drops:
            try:
                reported_drops = _reported_drops(values, c, strict=True)
                credited_drops = _planned_drop_settlement(active, reported_drops, won=status == 1)
            except ValueError:
                return 46, c.field(1, 2), 2
        if status == 1:
            if state["main"]["stamina"] < stamina_cost:
                return 46, c.field(1, 2), 2
            if row.get("lineId"):
                from modules29 import extra_story
                if not extra_story.can_settle(state, row, active):
                    return 46, c.field(1, 2), 2
            limit = _daily_limit(row)
            if limit:
                rollover_attempts(state, entering=True)
                if any(s["id"] == active["stage_id"] and s.get("enter_times", 0) >= limit
                       for s in state["stages"]):
                    return 46, c.field(1, 2), 2
            # Charge the full entry price for daily objectives. The one-time
            # rebate is a separate reward, never available to repeats or sweeps.
            state["main"]["stamina"] -= stamina_cost
            if first_story_win and row["difficulty"] in (2, 3):
                stamina_refund = stamina_cost // 2
                state["main"]["stamina"] += stamina_refund

        player_exp = avatar_exp = scoin = 0
        stage = next((x for x in state["stages"] if x["id"] == active["stage_id"]), None)
        if stage is None:
            stage = {"id": active["stage_id"], "progress": 0}
            state["stages"].append(stage)

        challenge_reply = b""
        if status == 1:
            earned = stage.setdefault("challenge_index_list", [])
            hcoin_list = row.get("challengeHCoin")
            default_hcoin = int(catalog["records"]["RewardData"][0].get("RewardHCoin", 5))
            for index in challenges:
                if index not in earned:
                    earned.append(index)
                    reward_hcoin = (
                        int(hcoin_list[index])
                        if isinstance(hcoin_list, list) and index < len(hcoin_list)
                        else default_hcoin
                    )
                    if state["main"].get("hcoin", 0) + reward_hcoin > 0xffffffff:
                        save.reload()
                        return 46, c.field(1, 2), 2
                    state["main"]["hcoin"] += reward_hcoin
                    challenge_reply += c.field(
                        6, c.field(1, index) + c.field(2, c.field(3, reward_hcoin))
                    )
            earned.sort()

            player_exp = int(row.get("playerExpReward", 0))
            avatar_exp = int(row.get("avatarExpReward", 0))
            scoin = int(row.get("scoinReward", 0))
            if row.get("activityId") == 1301 and not scoin and max_scoin > 0:
                # Weekend treasure has a pickup cap but no fixed clear award.
                scoin = reported_scoin
            if first_story_win:
                training_rate, coin_rate = _first_clear_rates(row)
                avatar_exp *= training_rate
                scoin *= coin_rate
            player_rows = catalog["records"]["PlayerLevelData"]
            from modules29.resource_recovery import grant_captain_exp
            try:
                player_exp = grant_captain_exp(state["main"], player_exp, earned=True)
                if 10104 <= active["stage_id"] <= 10115 and not stage.get("progress"):
                    player_exp += chapter_one_floor(state, active["stage_id"])
                if first_story_win:
                    player_exp += story_exp_floor(state, active["stage_id"])
            except ValueError:
                save.reload()
                return 46, c.field(1, 2), 2
            scoin = min(scoin, max(0, state["main"].get("scoin_limit", 100_000_000)
                                   - state["main"].get("scoin", 0)))
            state["main"]["scoin"] += scoin
            avatar_limit = next(
                r["avatarLevelLimit"] for r in player_rows if r["level"] == state["main"]["level"]
            )
            for avatar in state["avatars"]:
                if avatar.get("star") and avatar["id"] in active.get("avatar_ids", ()):
                    _add_exp(avatar, avatar_exp, catalog["records"]["AvatarLevelData"], avatar_limit)

            if not planned_drops:
                credited_drops = _reported_drops(values, c)
            try:
                _credit_drops(state, credited_drops, catalog, c, honor_level=planned_drops)
            except ValueError:
                save.reload()
                return 46, c.field(1, 2), 2

            stage["progress"] = int(row.get("maxProgress", 1))
            if main_story or row.get("lineId"):
                stage["is_done"] = True
            if limit:
                stage["enter_times"] = int(stage.get("enter_times", 0)) + 1

            if row.get("isChallenge"):
                from modules29 import extra_story
                extra_story.record_challenge_clear(state, row, active["avatar_ids"],
                                                   active.get("challenge_equipment"))
                from modules29 import chronicle_missions
                chronicle_missions.record_win(state, active["stage_id"], active.get("avatar_ids", ()), values)

            if row.get("isWeekday"):
                from modules29 import weekday_activity
                weekday_activity.record_clear(state, row)

            from modules29 import daily
            daily.record_victory(state, active, row, stamina_cost, main_story)
            if main_story:
                from modules29.onboarding import reconcile
                normalize_main_completion(state)
                reconcile(state)

        reply = (
            c.field(1, 0)
            + c.field(2, active["stage_id"])
            + c.field(3, player_exp)
            + c.field(4, avatar_exp)
            + c.field(5, scoin)
            + challenge_reply
            + c.field(7, 0)
            + c.field(8, stage.get("progress", 0))
            + c.field(22, status)
        )
        settlements = runtime.setdefault("settlements", [])
        receipt = {"digest": digest, "response": reply.hex()}
        if planned_drops:
            receipt.update(stage_id=active["stage_id"], end_status=status,
                           first_clear=active.get("first_clear", False), drop_plan=active["drop_plan"],
                           stamina_spent=stamina_cost if status == 1 else 0, stamina_refund=stamina_refund,
                           reported_drops=reported_drops, credited_drops=credited_drops)
        settlements.append(receipt)
        if len(settlements) > 64:
            del settlements[:-64]
        runtime["active"] = None
        save.commit()
        save.interrupted_stage = None
        return 46, reply, 0


# JP StageReviveCostData.Type1 indexed by StageData_Main.reviveCostType.
_REVIVE_COST = {
    1: (30, 30, 60, 60, 120, 120, 240, 240, 600, 600, 1080, 1080),
    9: (1, 1),
    10: (0, 30, 30, 60, 60, 120, 120, 240, 240, 600, 600, 1080),
}


def revive_rule(sid):
    if sid in (10510, 10706, 10802):
        return 1, 0
    if sid in (10704, 10707):
        return 9, 2
    return (10 if 10101 <= sid <= 10131 or 10201 <= sid <= 10232 else 1), 65535


def revive(save, body, c, catalog):
    """106 AvatarReviveReq -> 107. Only an active main-story battle can spend."""
    def reply(rc, count=0):
        return 107, c.field(1, rc) + c.field(2, count), rc

    if body not in (b'', c.field(1, 0), c.field(1, 1)):
        return reply(1)
    with save.lock:
        state = save.reload()
        active = state.get('stage_runtime', {}).get('active')
        meta = main_catalog()['stages'].get(str(active['stage_id'])) if active else None
        if not meta or not MainProgress(state).allows(meta):
            return reply(4)
        count = active.get('revive_times', 0)
        if type(count) is not int or count < 0:
            return reply(1)
        if body == c.field(1, 1):
            if count:
                save.interrupted_stage = None
            return reply(0 if count else 1, count)
        kind, limit = revive_rule(active['stage_id'])
        costs = _REVIVE_COST[kind]
        if count >= limit:
            return reply(3, count)
        # Offline rule beyond the twelve published tiers: hold the last price.
        cost = costs[min(count, len(costs) - 1)]
        if state['main'].get('hcoin', 0) < cost:
            return reply(2, count)
        state['main']['hcoin'] = state['main'].get('hcoin', 0) - cost
        active['revive_times'] = count + 1
        save.commit()
        save.interrupted_stage = None
        return reply(0, count + 1)


def reset_enter_times(save, body, c, catalog):
    """108 ResetStageEnterTimesReq -> 109 ResetStageEnterTimesRsp."""
    req = c.decode(body)
    if len(req.get(1, ())) != 1 or type(req[1][0]) is not int:
        return 109, c.field(1, 2), 2
    stage_id = req[1][0]
    row = stage_config(stage_id, catalog)
    if row is None:
        return 109, c.field(1, 2), 2
    with save.lock:
        state = save.reload()
        stage = next((x for x in state["stages"] if x["id"] == stage_id), None)
        if stage is None:
            return 109, c.field(1, 2), 2
        if not limited_story(stage_id):
            return 109, c.field(1, 4), 4
        if not MainProgress(state).allows(row):
            return 109, c.field(1, 2), 2
        if rollover_attempts(state):
            save.commit()
        if not stage.get("enter_times"):
            return 109, c.field(1, 4), 4
        resets = int(stage.get("reset_times", 0)) + 1
        max_resets = int(row.get("resetTimes", 0))
        if resets > max_resets:
            return 109, c.field(1, 4), 4
        cost = int(main_catalog().get("reset_costs", {}).get(str(resets), 50))
        if state["main"]["hcoin"] < cost:
            return 109, c.field(1, 3), 3
        state["main"]["hcoin"] -= cost
        stage["enter_times"] = 0
        stage["reset_times"] = resets
        save.commit()
    return 109, c.field(1, 0), 0


def inner_data_report(save, body, c, catalog):
    """131 StageInnerDataReportReq -> 132 StageInnerDataReportRsp."""
    c.decode(body)
    return 132, c.field(1, 0), 0


def act_difficulty(save, body, c, catalog):
    """556 GetStageActDifficultyReq -> 557 GetStageActDifficultyRsp."""
    c.decode(body)
    cat = main_catalog()
    state = save.reload()
    saved = {
        (int(r["act_id"]), int(r["difficulty"])): [int(x) for x in r.get("has_take_challenge_num_index", ())]
        for r in state.get("stage_act_difficulty_list", ())
    }
    groups = {}
    for entry in cat["act_challenges"].values():
        key = (int(entry["actId"]), int(entry["difficulty"]))
        groups[key] = saved.get(key, [])
    for key, indices in saved.items():
        groups.setdefault(key, indices)
    payload = bytearray(c.field(1, 0))
    for (act_id, diff), indices in sorted(groups.items()):
        row = c.field(1, act_id) + c.field(2, diff)
        for idx in sorted(set(indices)):
            row += c.field(3, idx)
        payload.extend(c.field(2, row))
    return 557, bytes(payload), 0


def take_act_challenge_reward(save, body, c, catalog):
    """558 TakeStageActChallengeRewardReq -> 559 TakeStageActChallengeRewardRsp."""
    from modules29 import missions_mail, presets_gm

    req = c.decode(body)
    if any(len(req.get(i, ())) != 1 or type(req[i][0]) is not int for i in (1, 2, 3)):
        return 559, c.field(1, 1), 1
    act_id, diff, idx = (req[i][0] for i in (1, 2, 3))
    cat = main_catalog()
    act_entry = cat["act_challenges"].get(f"{act_id}:{diff}")
    if act_entry is None:
        return 559, c.field(1, 1), 1
    tier = next((t for t in act_entry["tiers"] if int(t["index"]) == idx), None)
    if tier is None:
        return 559, c.field(1, 1), 1
    reward_def = cat["rewards"].get(str(tier["rewardId"]))
    if reward_def is None:
        return 559, c.field(1, 1), 1

    with save.lock:
        state = deepcopy(save.reload())
        earned_stars = MainProgress(state).act_stars(act_id, diff)
        if earned_stars < int(tier["num"]):
            return 559, c.field(1, 3), 3
        act_list = state.setdefault("stage_act_difficulty_list", [])
        rec = next(
            (r for r in act_list if int(r["act_id"]) == act_id and int(r["difficulty"]) == diff),
            None,
        )
        if rec is None:
            rec = {"act_id": act_id, "difficulty": diff, "has_take_challenge_num_index": []}
            act_list.append(rec)
        if idx in rec["has_take_challenge_num_index"]:
            return 559, c.field(1, 2), 2

        spec = {
            k: int(reward_def[k])
            for k in ("exp", "scoin", "hcoin", "stamina", "friends_point")
            if int(reward_def.get(k, 0)) > 0
        }
        items = []
        for it in reward_def.get("items", ()):
            kind = _classify_item(int(it["id"]))
            if kind is None:
                return 559, c.field(1, 1), 1
            items.append({"kind": kind, "id": int(it["id"]), "count": int(it["num"])})
        # One training supply per chapter/difficulty, tied to the original
        # top-tier receipt so replaying or reloading cannot grant it twice.
        if diff in (2, 3) and act_id % 100 == 1 and idx == 3:
            spec["skill_point"] = diff
            items.append(dict(kind="material", id=2005 if diff == 2 else 2008, count=5))
            if diff == 3 and act_id >= 301:
                items.append(dict(kind="material", id=6001, count=1))
        if items:
            spec["items"] = items
        try:
            reward_wire = missions_mail.grant_reward(state, spec, catalog, c)
        except ValueError:
            return 559, c.field(1, 1), 1

        rec["has_take_challenge_num_index"].append(idx)
        rec["has_take_challenge_num_index"].sort()
        presets_gm.replace_state(save, state)

    out = c.field(1, 0) + c.field(2, act_id) + c.field(3, diff) + c.field(4, idx)
    if reward_wire:
        out += c.field(5, reward_wire)
    return 559, out, 0


def _active_trials(state, now):
    return [r for r in state.get("local_snapshots", {}).get("trial_avatars", [])
            if r.get("end_time", 0) > now]


def trial_suit(sample):
    from modules29 import extra_story
    if sample in STORY_TRIAL_AVATARS:
        return STORY_TRIAL_AVATARS[sample]
    if sample in extra_story.TRIAL_AVATARS:
        return extra_story.TRIAL_AVATARS[sample]
    return TRIAL_CARDS.get(sample, {}).get("avatar")


def _valid_roster(state, row, ids, trial_ids):
    from modules29 import dispatch_jobs
    # Main story and Chronicles have preset descriptors. The weekday flag is a boolean.
    trial = row.get("trial")
    presets = trial["avatarList"] if isinstance(trial, dict) else ()
    suits = list(ids)
    if trial_ids:
        cards = set()
        if row.get("isWeekday") or str(row["levelId"]) in main_catalog()["stages"]:
            cards = {r["sample_id"] for r in _active_trials(state, int(time.time()))}
        for sample in trial_ids:
            if sample not in presets and (sample not in cards or sample not in TRIAL_CARDS):
                return False
            suits.append(trial_suit(sample))
    return len(suits) == len(set(suits)) and not dispatch_jobs.unavailable(state, suits)


def _trial_wire(row, c, first=False):
    # The first-show bit belongs to a single activation response, not the save.
    # Ignore true bits left in older saves on subsequent reads and reconnects.
    return c.field(1, row["sample_id"]) + c.field(2, row["end_time"]) + c.field(3, int(first))


def activate_trial(save, sample):
    """Single transaction shared by the avatar page (683) and the bag (251)."""
    from modules29 import presets_gm
    card = TRIAL_CARDS.get(sample)
    if not card:
        return 4, None
    with save.lock:
        state = deepcopy(save.reload())
        if not card["minimum"] <= state["main"]["level"] <= card["maximum"]:
            return 5, None
        now = int(time.time())
        active = _active_trials(state, now)
        if any(r["sample_id"] == sample for r in active):
            return 2, None
        stack = [m for m in state["materials"] if m["id"] == card["material"]]
        if len(stack) != 1 or stack[0]["num"] < 1:
            return 3, None
        # Equipment snapshots merge material rows, including an explicit zero.
        stack[0]["num"] -= 1
        trial = dict(sample_id=sample, end_time=now + card["days"] * 86400, is_first_show=False)
        state.setdefault("local_snapshots", {})["trial_avatars"] = active + [trial]
        presets_gm.replace_state(save, state)
        return 0, trial


def activate_trial_avatar(save, body, c, catalog):
    """683 ActivateTrialAvatarReq -> 684 ActivateTrialAvatarRsp."""
    req = c.decode(body)
    if set(req) != {1} or len(req[1]) != 1 or type(req[1][0]) is not int:
        return 684, c.field(1, 4), 4
    rc, trial = activate_trial(save, req[1][0])
    if rc:
        return 684, c.field(1, rc), rc
    return 684, c.field(1, 0) + c.field(2, _trial_wire(trial, c, first=True)), 0


def trial_avatar_list(save, body, c, catalog, *, activated=None):
    """685 GetTrialAvatarReq -> 686 GetTrialAvatarRsp, or bag activation update."""
    c.decode(body)
    rows = _active_trials(save.reload(), int(time.time()))
    entries = (c.field(2, _trial_wire(r, c, r["sample_id"] == activated)) for r in rows)
    return 686, c.field(1, 0) + b"".join(entries) + c.field(3, 1), 0


def save_client_data(save, body, c, catalog):
    """929 StageBattleSaveClientDataReq -> 930 StageBattleSaveClientDataRsp."""
    req = c.decode(body)
    act_id = req.get(2, [0])[0]
    raw = req.get(3, [b""])[0]
    if isinstance(raw, bytes) and act_id:
        with save.lock:
            state = save.reload()
            state.setdefault("stage_client_data", {})[str(act_id)] = raw.hex()
            save.commit()
    return 930, c.field(1, 0), 0


def load_client_data(save, body, c, catalog):
    """931 StageBattleLoadClientDataReq -> 932 StageBattleLoadClientDataRsp."""
    req = c.decode(body)
    act_id = req.get(1, [0])[0]
    hex_data = save.reload().get("stage_client_data", {}).get(str(act_id), "")
    out = c.field(1, 0) + c.field(2, act_id)
    if hex_data:
        out += c.field(3, bytes.fromhex(hex_data))
    return 932, out, 0


def finish_plot(save, body, c, catalog):
    """1883 FinishPlotReq -> 1884 FinishPlotRsp."""
    req = c.decode(body)
    plot_type = req.get(1, [0])[0]
    event_id = req.get(2, [0])[0]
    plot_id = req.get(3, [0])[0]
    dialog_id = req.get(4, [0])[0]
    if plot_id:
        with save.lock:
            state = save.reload()
            done = state.setdefault("finished_plots", [])
            if plot_id not in done:
                done.append(plot_id)
                save.commit()
    out = (
        c.field(1, 0)
        + c.field(2, plot_type)
        + c.field(3, event_id)
        + c.field(4, plot_id)
        + c.field(5, dialog_id)
    )
    return 1884, out, 0


def _is_story_full_cleared(state: dict, cat: dict, max_chapter: int | None = None) -> bool:
    """Return True if all main stages up to max_chapter (default all 11) are cleared with full stars and act chests claimed."""
    by_id = {int(r["id"]): r for r in state.get("stages", ())}
    target_stages = [
        s for s in cat["stages"].values()
        if max_chapter is None or int(s["chapterId"]) <= max_chapter
    ]
    for s in target_stages:
        row = by_id.get(s["levelId"])
        if row is None or int(row.get("progress", 0)) < int(s["maxProgress"]):
            return False
        want = int(s.get("challengeCount", 3))
        if len(set(int(x) for x in row.get("challenge_index_list", ()) if 0 <= int(x) < want)) < want:
            return False
    target_acts = {int(s["actId"]) for s in target_stages}
    claimed = {
        (int(r["act_id"]), int(r["difficulty"])): set(int(x) for x in r.get("has_take_challenge_num_index", ()))
        for r in state.get("stage_act_difficulty_list", ())
    }
    for entry in cat["act_challenges"].values():
        act_id = int(entry["actId"])
        if act_id not in target_acts:
            continue
        key = (act_id, int(entry["difficulty"]))
        want_idx = {int(t["index"]) for t in entry.get("tiers", ())}
        if not want_idx <= claimed.get(key, set()):
            return False
    return True


def gm_describe_story(state: dict) -> dict:
    """Summarize per-chapter Main Story progress and backup status for the GM Story tab."""
    cat = main_catalog()
    by_id = {int(r["id"]): r for r in state.get("stages", ())}
    total_stages = cleared_stages = total_stars = earned_stars = 0
    chapters = []
    for ch in cat["chapters"]:
        cid = int(ch["chapterId"])
        st_rows = [s for s in cat["stages"].values() if int(s["chapterId"]) == cid]
        c_total = len(st_rows)
        c_cleared = c_stars_total = c_stars_earned = 0
        diff_tot = {1: 0, 2: 0, 3: 0}
        diff_clr = {1: 0, 2: 0, 3: 0}
        for s in st_rows:
            d = int(s["difficulty"])
            diff_tot[d] = diff_tot.get(d, 0) + 1
            stars_max = int(s.get("challengeCount", 3))
            c_stars_total += stars_max
            row = by_id.get(s["levelId"])
            if row is not None:
                if int(row.get("progress", 0)) >= int(s["maxProgress"]):
                    c_cleared += 1
                    diff_clr[d] = diff_clr.get(d, 0) + 1
                c_stars_earned += len(
                    {int(x) for x in row.get("challenge_index_list", ()) if 0 <= int(x) < stars_max}
                )
        total_stages += c_total
        cleared_stages += c_cleared
        total_stars += c_stars_total
        earned_stars += c_stars_earned
        chapters.append({
            "id": cid,
            "total_stages": c_total,
            "cleared_stages": c_cleared,
            "total_stars": c_stars_total,
            "earned_stars": c_stars_earned,
            "normal_total": diff_tot[1],
            "normal_cleared": diff_clr[1],
            "hard_total": diff_tot[2],
            "hard_cleared": diff_clr[2],
            "supreme_total": diff_tot[3],
            "supreme_cleared": diff_clr[3],
            "up_to_full_cleared": _is_story_full_cleared(state, cat, cid),
        })
    backup = state.get("story_progress_backup")
    has_backup = isinstance(backup, dict) and isinstance(backup.get("stages"), list)
    backup_cleared = 0
    if has_backup:
        for r in backup["stages"]:
            cfg = cat["stages"].get(str(int(r.get("id", 0))))
            if cfg and int(r.get("progress", 0)) >= int(cfg["maxProgress"]):
                backup_cleared += 1
    return {
        "total_stages": total_stages,
        "cleared_stages": cleared_stages,
        "total_stars": total_stars,
        "earned_stars": earned_stars,
        "all_cleared_full_stars": _is_story_full_cleared(state, cat),
        "has_backup": has_backup,
        "backup_cleared_stages": backup_cleared,
        "chapters": chapters,
    }


def gm_unlock_all_story(state: dict, max_chapter: int | None = None) -> dict:
    """Unlock and full-star Main Story chapters 1..max_chapter (default all 11) + mark corresponding act chests claimed.
    Preserves any existing progress in chapters > max_chapter."""
    cat = main_catalog()
    chapter_ids = [int(c["chapterId"]) for c in cat["chapters"]]
    max_cid = max(chapter_ids)
    target_ch = max_cid if max_chapter is None else int(max_chapter)
    if target_ch < 1 or target_ch > max_cid:
        raise ValueError(f"invalid target chapter: {target_ch}")

    target_stages = [s for s in cat["stages"].values() if int(s["chapterId"]) <= target_ch]
    if _is_story_full_cleared(state, cat, target_ch):
        state.pop("story_unlock_all", None)
        return {
            "already_full": True,
            "target_chapter": target_ch,
            "unlocked_stages": len(target_stages),
            "updated": 0,
            "chapters": len([cid for cid in chapter_ids if cid <= target_ch]),
        }

    main_ids = {s["levelId"] for s in cat["stages"].values()}
    if not isinstance(state.get("story_progress_backup"), dict):
        state["story_progress_backup"] = {
            "stages": [deepcopy(r) for r in state.get("stages", ()) if int(r["id"]) in main_ids],
            "finished_chapter_list": list(state.get("finished_chapter_list", ())),
            "stage_act_difficulty_list": deepcopy(state.get("stage_act_difficulty_list", ())),
        }

    by_id = {int(r["id"]): r for r in state.setdefault("stages", [])}
    added = 0
    for s in target_stages:
        sid = s["levelId"]
        want_stars = list(range(int(s.get("challengeCount", 3))))
        max_prog = int(s["maxProgress"])
        row = by_id.get(sid)
        if row is None:
            row = {
                "id": sid,
                "progress": max_prog,
                "is_done": True,
                "challenge_index_list": want_stars,
            }
            state["stages"].append(row)
            by_id[sid] = row
            added += 1
        else:
            if (
                int(row.get("progress", 0)) < max_prog
                or row.get("is_done") is not True
                or sorted(set(row.get("challenge_index_list", ()))) != want_stars
            ):
                added += 1
            row["progress"] = max_prog
            row["is_done"] = True
            row["challenge_index_list"] = want_stars

    existing_finished = {int(x) for x in state.get("finished_chapter_list", ())}
    existing_finished.update(cid for cid in chapter_ids if cid <= target_ch)
    state["finished_chapter_list"] = sorted(existing_finished)

    # Mark act challenge tiers for acts in chapters 1..target_ch as claimed (preserving later chapters)
    target_acts = {int(s["actId"]) for s in target_stages}
    act_list = state.setdefault("stage_act_difficulty_list", [])
    by_act = {(int(r["act_id"]), int(r["difficulty"])): r for r in act_list}
    for entry in cat["act_challenges"].values():
        act_id = int(entry["actId"])
        if act_id not in target_acts:
            continue
        key = (act_id, int(entry["difficulty"]))
        want_idx = sorted({int(t["index"]) for t in entry.get("tiers", ())})
        rec = by_act.get(key)
        if rec is None:
            rec = {"act_id": key[0], "difficulty": key[1], "has_take_challenge_num_index": want_idx}
            act_list.append(rec)
            by_act[key] = rec
        else:
            rec["has_take_challenge_num_index"] = sorted(
                set(int(x) for x in rec.get("has_take_challenge_num_index", ())) | set(want_idx)
            )

    state.pop("story_unlock_all", None)
    return {
        "already_full": False,
        "target_chapter": target_ch,
        "unlocked_stages": len(target_stages),
        "updated": added,
        "chapters": len([cid for cid in chapter_ids if cid <= target_ch]),
    }


def gm_restore_story(state: dict) -> dict:
    """Restore Main Story progression from the pre-unlock snapshot (if present)."""
    backup = state.get("story_progress_backup")
    if not isinstance(backup, dict) or not isinstance(backup.get("stages"), list):
        raise ValueError("当前没有解锁前备份（仅在使用过「主线全通满星」后才可恢复）")
    cat = main_catalog()
    main_ids = {s["levelId"] for s in cat["stages"].values()}
    non_main = [r for r in state.get("stages", ()) if int(r["id"]) not in main_ids]
    restored_main = deepcopy(backup["stages"])
    state["stages"] = non_main + restored_main
    state["finished_chapter_list"] = list(backup.get("finished_chapter_list", ()))
    state["stage_act_difficulty_list"] = deepcopy(backup.get("stage_act_difficulty_list", ()))
    state.pop("story_progress_backup", None)
    state.pop("story_unlock_all", None)
    return {"restored_stages": len(restored_main)}


def gm_reset_story(state: dict) -> dict:
    """Reset Main Story progression completely back to 1-1 for fresh linear playthrough."""
    cat = main_catalog()
    main_ids = {s["levelId"] for s in cat["stages"].values()}
    state["stages"] = [r for r in state.get("stages", []) if int(r["id"]) not in main_ids]
    state["finished_chapter_list"] = []
    state["stage_act_difficulty_list"] = []
    state.pop("story_progress_backup", None)
    state.pop("story_unlock_all", None)
    return {"cleared_main_stages": len(main_ids)}


def world_map(save, body, codec, catalog):
    """Return the current main-story entry schedule from verified table rows."""
    from datetime import datetime, timedelta, timezone

    codec.decode(body)
    from modules29.entry_snapshots import _TABLES

    maps = {row["ID"]: row for row in _TABLES["WorldMap"]["rows"]}
    schedules = _TABLES["WorldMapSchedule"]["rows"]
    local_zone = timezone(timedelta(hours=8))
    now = int(datetime.now(timezone.utc).timestamp())
    payload = codec.field(1, 0)
    for schedule in schedules:
        if schedule["WorldMapID"] not in maps:
            raise ValueError("world-map schedule references an unknown entry")
        begin_ts, end_ts, advance_ts = (
            int(datetime.fromisoformat(schedule[key]).replace(tzinfo=local_zone).timestamp())
            for key in ("BeginTime", "EndTime", "AdvanceTime")
        )
        if begin_ts <= now <= end_ts:
            values = (
                schedule["WorldMapID"],
                begin_ts,
                end_ts,
                schedule["HighLightMinLv"],
                schedule["HighLightMaxLv"],
                schedule["Weight"],
                advance_ts,
                schedule["ID"],
            )
            row = b"".join(codec.field(tag, value) for tag, value in enumerate(values, 1))
            payload += codec.field(2, row)
    return 1114, payload, 0
