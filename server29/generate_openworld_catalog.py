"""Generate JP 2.9 OpenWorld catalog (Sakura Samsara MapId=1 + Schicksal HQ MapId=2) from r2a3-v2-excel.assets."""
import json
import sys
import dev_paths29
from pathlib import Path

sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy

SOURCE = dev_paths29.WORK / 'bh3-2019-build/p10b3/overlay-r28d-shop/members/r2a3-v2-excel.assets'
OUT = Path(__file__).resolve().parent / "fixtures" / "openworld_catalog.json"

WANT_TABLES = {
    "OpenWorldMap",
    "OpenWorldCycleData",
    "OpenWorldStoryData",
    "OpenWorldQuestData",
    "OpenWorldQuestLevel",
    "OpenWorldQuestSlot",
    "OpenWorldCookData",
    "OpenWorldBossData",
    "OpenWorldBossLevelData",
    "OpenWorldLocation",
    "ServantSkillData",
    "MechPaper",
    "MechData",
    "MechTDReward",
    "RewardData",
}


def _parse_int_list(val):
    if isinstance(val, list):
        return [int(x) for x in val if int(x or 0) > 0]
    if isinstance(val, str):
        return [int(x.strip()) for x in val.split(",") if x.strip().isdigit() and int(x.strip()) > 0]
    return []


def _extract_reward(row: dict) -> dict:
    items = []
    for i in range(1, 7):
        iid = int(row.get(f"RewardItem{i}ID", 0) or 0)
        num = int(row.get(f"RewardItem{i}Num", 0) or 0)
        lv = int(row.get(f"RewardItem{i}Level", 0) or 0)
        if iid > 0 and num > 0:
            items.append({"id": iid, "num": num, "level": max(1, lv)})
    return {
        "exp": int(row.get("RewardExp", 0) or 0),
        "scoin": int(row.get("RewardSCoin", 0) or 0),
        "hcoin": int(row.get("RewardHCoin", 0) or 0),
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

    rewards_raw = {int(r["RewardID"]): _extract_reward(r) for r in tables["RewardData"] if int(r.get("RewardID", 0) or 0) > 0}
    needed_rewards = set()

    # 1. Maps (MapId 1 & 2)
    maps = {}
    for r in tables["OpenWorldMap"]:
        mid = int(r.get("MapId", 0) or 0)
        if mid not in (1, 2):
            continue
        maps[str(mid)] = {
            "map_id": mid,
            "map_type": int(r.get("MapType", 1) or 1),
            "unlock_lv": int(r.get("UnlockLv", 16) or 16),
            "unlock_story_id": int(r.get("UnlockStoryId", 0) or 0),
            "quest_slot_num": int(r.get("QuestSlotNum", 5) or 5),
            "quest_settle_type": int(r.get("QuestSettleType", 0) or 0),
            "default_spawn_point": "Teleport_1" if mid == 1 else "AreaB_Born",
            "default_area_id": 101 if mid == 1 else 201,
        }

    # 2. Cycles (1..4 for Map 1, 11..14 for Map 2)
    cycles = {}
    for r in tables["OpenWorldCycleData"]:
        cid = int(r.get("cycle", 0) or 0)
        rid = int(r.get("finishreward", 0) or 0)
        if rid > 0:
            needed_rewards.add(rid)
        cycles[str(cid)] = {
            "cycle": cid,
            "map_id": int(r.get("cycleMap", 1) or 1),
            "level": int(r.get("level", 1) or 1),
            "need_story": int(r.get("needstory", 0) or 0),
            "end_story": int(r.get("endstory", 0) or 0),
            "finish_reward": rid,
        }

    # 3. Stories
    stories = {}
    for r in tables["OpenWorldStoryData"]:
        sid = int(r.get("StoryID", 0) or 0)
        if sid <= 0:
            continue
        rid = int(r.get("HuntRewardItem", 0) or 0)
        if rid > 0:
            needed_rewards.add(rid)
        stories[str(sid)] = {
            "story_id": sid,
            "map_id": int(r.get("StoryMap", 1) or 1),
            "cycle": int(r.get("Cycle", 1) or 1),
            "pre_story": _parse_int_list(r.get("PreStory")),
            "max_count": max(1, int(r.get("MaxCount", 1) or 1)),
            "reward_id": rid,
        }

    # 4. Quests (Map 1 & 2, compact)
    quests = {}
    quests_by_map = {"1": [], "2": []}
    for r in tables["OpenWorldQuestData"]:
        qid = int(r.get("questId", 0) or 0)
        qmap = int(r.get("questMap", 0) or 0)
        if qid <= 0 or qmap not in (1, 2):
            continue
        rid = int(r.get("rewardId", 0) or 0)
        if rid > 0:
            needed_rewards.add(rid)
        buffs = _parse_int_list(r.get("buff"))
        debuffs = _parse_int_list(r.get("debuff"))
        entry = {
            "quest_id": qid,
            "map_id": qmap,
            "area_id": int(r.get("questArea", 101 if qmap == 1 else 201) or 101),
            "rarity": int(r.get("rarity", 1) or 1),
            "stamina_cost": int(r.get("staminaCost", 0) or 0),
            "reward_id": rid,
            "slot_cost": max(1, int(r.get("slotCost", 1) or 1)),
            "buff_id": buffs[0] if buffs else 0,
            "debuff_id": debuffs[0] if debuffs else 0,
        }
        quests[str(qid)] = entry
        quests_by_map[str(qmap)].append(qid)

    # 5. Quest Levels
    quest_levels = {"1": {}, "2": {}}
    for r in tables["OpenWorldQuestLevel"]:
        mid = int(r.get("MapId", 0) or 0)
        qlv = int(r.get("questLevel", 0) or 0)
        if mid not in (1, 2) or qlv <= 0:
            continue
        cr = int(r.get("completeReward", 0) or 0)
        kr = int(r.get("keyQuestReward", 0) or 0)
        if cr > 0:
            needed_rewards.add(cr)
        if kr > 0:
            needed_rewards.add(kr)
        quest_levels[str(mid)][str(qlv)] = {
            "level": qlv,
            "need_star": max(1, int(r.get("levelupNeedStar", 1) or 1)),
            "complete_reward": cr,
            "key_quest_id": int(r.get("keyQuestID", 0) or 0),
            "key_quest_reward": kr,
        }

    # 6. Cooks
    cooks = {}
    for r in tables["OpenWorldCookData"]:
        cid = int(r.get("CookID", 0) or 0)
        if cid <= 0:
            continue
        costs = []
        for c in r.get("CostMaterialsList") or []:
            iid = int(c.get("item1", 0) or 0)
            num = int(c.get("item2", 0) or 0)
            if iid > 0 and num > 0:
                costs.append({"id": iid, "num": num})
        eff = _parse_int_list(r.get("EffectParam"))
        cooks[str(cid)] = {
            "cook_id": cid,
            "name": str(r.get("CookName", "")),
            "unlock_lv": int(r.get("UnlockQuestLv", 1) or 1),
            "daily_times": max(1, int(r.get("DailyTimes", 1) or 1)),
            "effect_param": eff[0] if eff else cid,
            "costs": costs,
        }

    # 7. Bosses
    bosses = {}
    for r in tables["OpenWorldBossData"]:
        bid = int(r.get("bossID", 0) or 0)
        if bid <= 0:
            continue
        rid = int(r.get("killRewardID", 0) or 0)
        if rid > 0:
            needed_rewards.add(rid)
        bosses[str(bid)] = {
            "boss_id": bid,
            "base_hp": int(r.get("bossBaseHP", 30000) or 30000),
            "kill_reward_id": rid,
        }

    # 8. Tech / Servant skills
    tech_skills = {}
    for r in tables["ServantSkillData"]:
        sid = int(r.get("SkillID", 0) or 0)
        if sid <= 0:
            continue
        tech_skills[str(sid)] = {
            "skill_id": sid,
            "unlock_lv": int(r.get("UnlockLv", 1) or 1),
            "skill_type": int(r.get("SkillType", 1) or 1),
        }

    # 9. Mecha papers, mechas, and TD rewards
    mech_papers = {}
    for r in tables["MechPaper"]:
        pid = int(r.get("PaperID", 0) or 0)
        if pid <= 0:
            continue
        costs = []
        for c in r.get("NeedMaterial") or []:
            iid = int(c.get("ID", 0) or 0)
            num = int(c.get("Num", 0) or 0)
            if iid > 0 and num > 0:
                costs.append({"id": iid, "num": num})
        mech_papers[str(pid)] = {
            "paper_id": pid,
            "name": str(r.get("Name", "")),
            "unlock_lv": int(r.get("UnlockLevel", 1) or 1),
            "costs": costs,
        }

    mechs = []
    for r in tables["MechData"]:
        mid = int(r.get("ID", 0) or 0)
        if mid > 0:
            mechs.append({
                "id": mid,
                "rarity": int(r.get("Rarity", 1) or 1),
                "can_ride": int(r.get("CanRide", 0) or 0),
                "type": int(r.get("Type", 1) or 1),
            })

    mech_td_rewards = {}
    for r in tables["MechTDReward"]:
        rid = int(r.get("Reward", 0) or 0)
        if rid > 0:
            needed_rewards.add(rid)
        key = f"{int(r.get('Stage', 1) or 1)}:{int(r.get('Difficulty', 1) or 1)}"
        mech_td_rewards.setdefault(key, []).append({
            "id": int(r.get("ID", 0) or 0),
            "score": int(r.get("Score", 0) or 0),
            "reward_id": rid,
        })

    rewards = {str(rid): rewards_raw[rid] for rid in sorted(needed_rewards) if rid in rewards_raw}

    catalog = {
        "maps": maps,
        "cycles": cycles,
        "stories": stories,
        "quests": quests,
        "quests_by_map": quests_by_map,
        "quest_levels": quest_levels,
        "cooks": cooks,
        "bosses": bosses,
        "tech_skills": tech_skills,
        "mech_papers": mech_papers,
        "mechs": mechs,
        "mech_td_rewards": mech_td_rewards,
        "rewards": rewards,
    }
    OUT.write_text(json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"Wrote {OUT} ({OUT.stat().st_size} bytes): "
        f"maps={len(maps)} cycles={len(cycles)} stories={len(stories)} "
        f"quests={len(quests)} cooks={len(cooks)} bosses={len(bosses)} "
        f"tech_skills={len(tech_skills)} mech_papers={len(mech_papers)} "
        f"mechs={len(mechs)} rewards={len(rewards)}"
    )


if __name__ == "__main__":
    main()
