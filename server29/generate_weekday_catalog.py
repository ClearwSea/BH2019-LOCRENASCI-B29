"""Generate complete 2.9 Weekday / Material & Boss Advent Activity catalog (19 activities, 180 stages)."""
import json
import sys
import dev_paths29
from pathlib import Path

sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy

SOURCE = dev_paths29.REFERENCE / 'v29-excel.cab'
LOCAL_MODES = Path(__file__).resolve().parent / "fixtures" / "local_modes_catalog.json"
OUT = Path(__file__).resolve().parent / "fixtures" / "stage_weekday_catalog.json"

ACTIVITY_NAMES = {
    1001: "女武神训练·周一（生物芯片）",
    1002: "女武神训练·周二（异能芯片）",
    1003: "女武神训练·周三（机械芯片）",
    1004: "女武神训练·周四（全属性芯片）",
    1005: "女武神训练·周五（装备经验）",
    1301: "周末金币关（吼姆的宝藏）",
    1501: "漂流迷界·周二（武器进化）",
    1511: "漂流迷界·周四（圣痕进化）",
    1521: "漂流迷界·周日（通用进化）",
    1531: "漂流迷界·周三/六（进阶材料）",
    1541: "漂流迷界·周一/五（突破材料）",
    1601: "崩坏降临·暴食的奥义",
    1611: "崩坏降临·布洛妮娅的背叛",
    1621: "崩坏降临·温蒂的复仇",
    1631: "崩坏降临·天父的终响",
    1641: "崩坏降临·巨兽再袭",
    1651: "崩坏降临·少女银狼",
    1661: "崩坏降临·崩坏的风",
    1671: "崩坏降临·不灭城堡",
    34214: "苍青月华（苍骑士·月魂试用）",
}

WEEKDAY_BOSS_DAYS = {
    1601: [1, 5],
    1611: [2, 6],
    1621: [3, 7],
    1631: [4, 7],
    1641: [1, 4],
    1651: [2, 5],
    1661: [3, 6],
    1671: [6, 7],
    34214: [1, 2, 3, 4, 5, 6, 7],
}


def main():
    lm = json.loads(LOCAL_MODES.read_text(encoding="utf8"))
    lm_by_id = {int(a["id"]): a for a in lm.get("activities", [])}
    target_ids = sorted(set(lm_by_id.keys()) | set(WEEKDAY_BOSS_DAYS.keys()))

    want = {"WeekDayActivity", "StageData_Main", "RewardData"}
    tables = {}
    for obj in UnityPy.load(str(SOURCE)).objects:
        if obj.type.name == "MonoBehaviour" and obj.peek_name() in want:
            t = obj.read_typetree()
            tables[t["m_Name"]] = t["itemList"]
    missing = want - set(tables)
    if missing:
        raise ValueError(f"missing tables: {missing}")

    wd_by_id = {int(r["weekDayActivityID"]): r for r in tables["WeekDayActivity"]}
    stage_by_id = {int(r["levelId"]): r for r in tables["StageData_Main"]}
    reward_by_id = {int(r["RewardID"]): r for r in tables["RewardData"]}

    activities = []
    stages = {}
    for aid in target_ids:
        row = wd_by_id[aid]
        lm_row = lm_by_id.get(aid, {})
        sids = [int(x) for x in (row.get("levelIDList") or lm_row.get("stages") or [])]
        days = [int(d) for d in (lm_row.get("days") or WEEKDAY_BOSS_DAYS.get(aid, []))]
        activities.append({
            "activityId": aid,
            "name": ACTIVITY_NAMES.get(aid, f"材料活动 {aid}"),
            "seriesId": int(row.get("seriesID", 0)),
            "days": days,
            "minPlayerLevel": int(row.get("minPlayerLevel", 15)),
            "maxEnterTimes": int(row.get("maxEnterTimes", 1)),
            "activityCoinEnable": bool(row.get("activityCoinEnable", 0)),
            "activityCoinCost": int(row.get("activityCoinCost", 0)),
            "activityCoinReturn": float(row.get("activityCoinReturn", 0.0)),
            "activityCoinID": int(row.get("activityCoinID", 7034)),
            "openScoinCost": int(row.get("openScoinCost", 3000)),
            "stages": sids,
        })
        for sid in sids:
            st = stage_by_id.get(sid)
            if st is None:
                continue
            ch_list = st.get("challengeList") or []
            ch_hcoin = []
            for ch in ch_list:
                rid = int(ch.get("rewardId", 0))
                rw = reward_by_id.get(rid)
                ch_hcoin.append(int(rw.get("RewardHCoin", 5)) if rw else 5)
            stages[str(sid)] = {
                "levelId": sid,
                "activityId": aid,
                "isWeekday": True,
                "type": int(st.get("type", 2)),
                "difficulty": int(st.get("difficulty", 1)),
                "enterTimes": int(st.get("enterTimes", 65535)),
                "staminaCost": int(st.get("staminaCost", 0)),
                "playerExpReward": int(st.get("playerExpReward", 0)),
                "avatarExpReward": int(st.get("avatarExpReward", 0)),
                "scoinReward": int(st.get("scoinReward", 0)),
                "maxAvatarExpReward": int(st.get("maxAvatarExpReward", 0)),
                "maxScoinReward": int(st.get("maxScoinReward", 0)),
                "maxProgress": max(1, int(st.get("maxProgress", 1))),
                "unlockPlayerLevel": int(st.get("unlockPlayerLevel", 15)),
                "preLevelID": [int(x) for x in (st.get("preLevelID") or []) if int(x) > 0],
                "challengeCount": len(ch_list),
                "challengeHCoin": ch_hcoin,
                "trial": False,
            }

    payload = {
        "source": "CN 2.9 v29-excel.cab WeekDayActivity + StageData_Main + RewardData (11 material + 8 boss advent single-player activities)",
        "activities": activities,
        "stages": stages,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Generated {OUT}: {len(activities)} activities, {len(stages)} stages")


if __name__ == "__main__":
    main()
