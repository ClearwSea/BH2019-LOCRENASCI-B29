"""Generate complete JP 2.9 Dirac Sea (OpenworldEndless, endless_type=2) catalog from v29-excel.cab."""
import json
import sys
import dev_paths29
from pathlib import Path

sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy

SOURCE = dev_paths29.REFERENCE / 'v29-excel.cab'
OUT = Path(__file__).resolve().parent / "fixtures" / "ow_endless_catalog.json"

WANT_TABLES = {
    "OWEndlessPlayerGroup",
    "OWEndlessGroup",
    "OWEndlessBattleConfig",
    "OWEndlessAreaScoreConfig",
    "OWEndlessMonsterGroupScore",
    "OWEndlessBattleArea",
    "OWEndlessEnvironment",
    "OWEndlessItem",
    "OWEndlessItemEffect",
    "OWEndlessInvade",
    "OWEndlessPlayerBaseReward",
    "EndlessGroup",
    "RewardData",
}


def _extract_reward(row: dict) -> dict:
    items = []
    for i in range(1, 7):
        iid = int(row.get(f"RewardItem{i}ID", 0) or 0)
        num = int(row.get(f"RewardItem{i}Num", 0) or 0)
        lv = int(row.get(f"RewardItem{i}Level", 0) or 0)
        if iid > 0 and num > 0:
            items.append({"id": iid, "num": num, "level": lv})
    return {
        "hcoin": int(row.get("RewardHCoin", 0) or 0),
        "scoin": int(row.get("RewardSCoin", 0) or 0),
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

    base_hard_by_group = {
        int(r["groupLevel"]): float(r.get("baseHardLevel", 10.0))
        for r in tables["EndlessGroup"]
    }

    player_groups = [
        {
            "playerGroup": int(r["playerGroup"]),
            "minPlayerLevel": int(r["minPlayerLevel"]),
            "maxPlayerLevel": int(r["maxPlayerLevel"]),
        }
        for r in sorted(tables["OWEndlessPlayerGroup"], key=lambda x: int(x["playerGroup"]))
    ]

    groups = []
    reward_ids = set()
    for r in sorted(tables["OWEndlessGroup"], key=lambda x: int(x["GroupLevel"])):
        gl = int(r["GroupLevel"])
        pr = int(r.get("prototeRewardID", 0) or 0)
        nr = int(r.get("normalRewardID", 0) or 0)
        dr = int(r.get("demoteRewardID", 0) or 0)
        for rid in (pr, nr, dr):
            if rid > 0:
                reward_ids.add(rid)
        groups.append({
            "groupLevel": gl,
            "playerGroup": int(r["playerGroup"]),
            "groupHardLevel": int(r["groupHardLevel"]),
            "isGlobal": int(r.get("isGlobal", 0)),
            "extraScore": int(r.get("ExtraScore", 1000)),
            "extraScoreTime": int(r.get("ExtraScoreTime", 300)),
            "promoteRank": int(r.get("promoteRank", 5)),
            "demoteRank": int(r.get("demoteRank", 16)),
            "promoteRewardID": pr,
            "normalRewardID": nr,
            "demoteRewardID": dr,
            "baseHardLevel": base_hard_by_group.get(gl, 10.0),
        })

    battle_configs = [
        {
            "battleConfigID": int(r["BattleConfigID"]),
            "environmentIDList": [int(v) for v in r.get("EnvironmentIDList", [])],
            "areaIDList": [int(v) for v in r.get("AreaIDList", [])],
            "bossAreaIDList": [int(v) for v in r.get("BossAreaIDList", [])],
            "mapID": int(r.get("MapID", 301)),
            "areaScoreConfigID": int(r["AreaScoreConfigID"]),
        }
        for r in sorted(tables["OWEndlessBattleConfig"], key=lambda x: int(x["BattleConfigID"]))
    ]

    area_score_configs = {}
    for r in sorted(tables["OWEndlessAreaScoreConfig"], key=lambda x: int(x["AreaScoreConfigID"])):
        scid = int(r["AreaScoreConfigID"])
        floors = []
        for s in r.get("MonsterScoreConfig", []):
            floors.append([int(x) for x in str(s).split(":") if x.strip()])
        area_score_configs[str(scid)] = {
            "areaScoreConfigID": scid,
            "monsterFloors": floors,
            "bossGroups": [int(v) for v in r.get("BossScoreConfig", [])],
        }

    monster_group_scores = {
        str(int(r["MonsterGroupID"])): int(r["Score"])
        for r in sorted(tables["OWEndlessMonsterGroupScore"], key=lambda x: int(x["MonsterGroupID"]))
    }

    battle_areas = [
        {
            "battleID": int(r["battleID"]),
            "areaId": int(r["areaId"]),
            "battleArea": str(r.get("battleArea", "")),
            "trapMaxNum": int(r.get("trapMaxNum", 3)),
            "trapQueueNum": int(r.get("trapQueueNum", 5)),
        }
        for r in sorted(tables["OWEndlessBattleArea"], key=lambda x: int(x["battleID"]))
    ]

    environments = [
        {
            "environmentID": int(r["EnvironmentID"]),
            "monsterTypeID": int(r["MonsterTypeID"]),
            "buffID": int(r["BuffID"]),
            "mapID": int(r.get("MapID", 301)),
        }
        for r in sorted(tables["OWEndlessEnvironment"], key=lambda x: int(x["EnvironmentID"]))
    ]

    items = {
        str(int(r["ID"])): {
            "id": int(r["ID"]),
            "type": int(r["type"]),
            "rarity": int(r.get("rarity", 1)),
            "paramTime": int(r.get("paramTime", 0)),
            "paramScore": int(r.get("paramScore", 0)),
            "relateBuff": int(r.get("RelateBuff", 0)),
            "comment": str(r.get("comment", "")),
        }
        for r in sorted(tables["OWEndlessItem"], key=lambda x: int(x["ID"]))
    }

    item_effects = {
        str(int(r["typeID"])): {
            "typeID": int(r["typeID"]),
            "limitType": int(r.get("limitType", 0)),
            "bagAmount": int(r.get("bagAmount", 99)),
            "effectAmount": int(r.get("effectAmount", 1)),
            "clearType": int(r.get("clearType", 0)),
        }
        for r in sorted(tables["OWEndlessItemEffect"], key=lambda x: int(x["typeID"]))
    }

    invades_by_hard = {}
    for r in sorted(tables["OWEndlessInvade"], key=lambda x: int(x["InvadeID"])):
        hl = str(int(r["GroupLevel"]))
        if hl not in invades_by_hard:
            invades_by_hard[hl] = {
                "invadeID": int(r["InvadeID"]),
                "invadeScore": int(r.get("InvadeScore", 2000)),
                "avatarMaxNum": int(r.get("AvatarMaxNum", 6)),
            }

    base_rewards = []
    for r in sorted(tables["OWEndlessPlayerBaseReward"], key=lambda x: (int(x["groupLevel"]), int(x["minScore"]))):
        rid = int(r["RewardID"])
        reward_ids.add(rid)
        base_rewards.append({
            "groupLevel": int(r["groupLevel"]),
            "minScore": int(r["minScore"]),
            "rewardID": rid,
        })

    reward_by_id = {int(r["RewardID"]): r for r in tables["RewardData"]}
    rewards = {
        str(rid): _extract_reward(reward_by_id[rid])
        for rid in sorted(reward_ids)
        if rid in reward_by_id
    }

    out = {
        "source": "JP 2.9 v29-excel.cab (OWEndless* + RewardData)",
        "player_groups": player_groups,
        "groups": groups,
        "battle_configs": battle_configs,
        "area_score_configs": area_score_configs,
        "monster_group_scores": monster_group_scores,
        "battle_areas": battle_areas,
        "environments": environments,
        "items": items,
        "item_effects": item_effects,
        "invades_by_hard": invades_by_hard,
        "base_rewards": base_rewards,
        "rewards": rewards,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(
        f"Wrote {OUT}: {len(groups)} groups, {len(battle_configs)} battle_configs, "
        f"{len(area_score_configs)} score_configs, {len(monster_group_scores)} monster_groups, "
        f"{len(battle_areas)} battle_areas, {len(items)} items, {len(base_rewards)} base_rewards, "
        f"{len(rewards)} rewards"
    )


if __name__ == "__main__":
    main()
