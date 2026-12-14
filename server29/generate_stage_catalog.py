"""Generate complete Main Story (Ch.1~11, 628 stages) catalog from verified 2.9 Excel assets."""
import dev_paths29
from pathlib import Path
import json
import zipfile
import UnityPy

APK_DEFAULT = dev_paths29.WORK / 'bh3-2019-dyn-check/p3/apk/all-scenes/jp29-route2-v2-cn-p3-all-scenes-signed.apk'
OUT_PATH = Path(__file__).resolve().parent / "fixtures" / "stage_main_catalog.json"


def _extract_rows(obj):
    tree = obj.read_typetree()
    return (
        tree.get("m_DataList")
        or tree.get("dataList")
        or next((v for v in tree.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [])
    )


def build_catalog(apk_path: Path = APK_DEFAULT) -> dict:
    wanted = {
        "StageData_Main",
        "ChapterData",
        "ActChallengeData",
        "RewardData",
        "LevelTrialData",
        "StageResetCostData",
    }
    tables = {}
    with zipfile.ZipFile(apk_path) as z:
        data = z.read("assets/bin/Data/r2a3-v2-excel.assets")
    env = UnityPy.load(data)
    for obj in env.objects:
        if obj.type.name == "MonoBehaviour":
            d = obj.read()
            nm = getattr(d, "m_Name", "")
            if nm in wanted:
                tables[nm] = _extract_rows(obj)

    reward_by_id = {int(r["RewardID"]): r for r in tables["RewardData"]}
    trial_by_stage = {}
    for row in tables.get("LevelTrialData", ()):
        sid = int(row.get("stageID") or 0)
        if sid:
            trial_by_stage[sid] = {
                "avatarList": [int(x) for x in row.get("avatarList", ()) if int(x)],
                "fakeAvatarID": int(row.get("fakeAvatarID") or 0),
                "allowedPlayerAvatar": int(row.get("allowedPlayerAvatar") or 0),
            }

    stages = {}
    main_acts = set()
    needed_rewards = {1}
    for r in tables["StageData_Main"]:
        if int(r.get("type") or 0) != 1:
            continue
        lid = int(r["levelId"])
        act_id = int(r.get("actId") or 0)
        if act_id:
            main_acts.add(act_id)
        challenges = [x for x in r.get("challengeList", ()) if isinstance(x, dict) or x]
        challenge_hcoins = []
        for ch in challenges:
            rid = int(ch.get("rewardId") or 1) if isinstance(ch, dict) else 1
            rw = reward_by_id.get(rid, reward_by_id.get(1, {}))
            challenge_hcoins.append(int(rw.get("RewardHCoin") or 5))
        pre_ids = [int(x) for x in r.get("preLevelID", ()) if int(x)]
        entry = {
            "levelId": lid,
            "chapterId": int(r.get("chapterId") or 0),
            "actId": act_id,
            "sectionId": int(r.get("sectionId") or 0),
            "difficulty": int(r.get("difficulty") or 1),
            "type": 1,
            "enterTimes": int(r.get("enterTimes") or 99),
            "resetType": int(r.get("resetType") or 0),
            "resetCostType": int(r.get("resetCostType") or 0),
            "resetTimes": int(r.get("resetTimes") or 0),
            "staminaCost": int(r.get("staminaCost") or 0),
            "playerExpReward": int(r.get("playerExpReward") or 0),
            "avatarExpReward": int(r.get("avatarExpReward") or 0),
            "scoinReward": int(r.get("scoinReward") or 0),
            "maxAvatarExpReward": int(r.get("maxAvatarExpReward") or 0),
            "maxScoinReward": int(r.get("maxScoinReward") or 0),
            "maxProgress": int(r.get("maxProgress") or 1),
            "unlockPlayerLevel": int(r.get("unlockPlayerLevel") or 1),
            "unlockStarNum": int(r.get("unlockStarNum") or 0),
            "preLevelID": pre_ids,
            "challengeCount": len(challenges),
            "challengeHCoin": challenge_hcoins,
        }
        if lid in trial_by_stage:
            entry["trial"] = trial_by_stage[lid]
        stages[str(lid)] = entry

    act_challenges = {}
    for r in tables.get("ActChallengeData", ()):
        act_id = int(r.get("actId") or 0)
        diff = int(r.get("difficulty") or 1)
        if act_id not in main_acts:
            continue
        tiers = []
        for idx in (1, 2, 3):
            num = int(r.get(f"challengeNum{idx}") or 0)
            rid = int(r.get(f"RewardID{idx}") or 0)
            if num > 0 and rid > 0:
                tiers.append({"index": idx, "num": num, "rewardId": rid})
                needed_rewards.add(rid)
        if tiers:
            act_challenges[f"{act_id}:{diff}"] = {
                "actId": act_id,
                "difficulty": diff,
                "tiers": tiers,
            }

    rewards = {}
    for rid in sorted(needed_rewards):
        rw = reward_by_id.get(rid)
        if not rw:
            continue
        items = []
        for i in range(1, 6):
            iid = int(rw.get(f"RewardItem{i}ID") or 0)
            inum = int(rw.get(f"RewardItem{i}Num") or 0)
            ilv = int(rw.get(f"RewardItem{i}Level") or 0)
            if iid > 0 and inum > 0:
                items.append({"id": iid, "level": ilv, "num": inum})
        rewards[str(rid)] = {
            "exp": int(rw.get("RewardExp") or 0),
            "scoin": int(rw.get("RewardSCoin") or 0),
            "hcoin": int(rw.get("RewardHCoin") or 0),
            "stamina": int(rw.get("RewardStamina") or 0),
            "friends_point": int(rw.get("RewardFriendPoint") or 0),
            "items": items,
        }

    chapters = [
        {
            "chapterId": int(r["chapterId"]),
            "chapterMaxLevelID": int(r.get("chapterMaxLevelID") or 0),
        }
        for r in tables.get("ChapterData", ())
    ]

    reset_costs = {}
    for r in tables.get("StageResetCostData", ()):
        t = int(r.get("times") or 0)
        arr = r.get("Type1") or []
        if t > 0 and len(arr) >= 2:
            reset_costs[str(t)] = int(arr[1])

    return {
        "source": str(apk_path.name),
        "stage_count": len(stages),
        "chapter_count": len(chapters),
        "act_challenge_count": len(act_challenges),
        "trial_stage_count": sum(1 for s in stages.values() if "trial" in s),
        "chapters": chapters,
        "stages": stages,
        "act_challenges": act_challenges,
        "rewards": rewards,
        "reset_costs": reset_costs,
    }


if __name__ == "__main__":
    cat = build_catalog()
    OUT_PATH.write_text(json.dumps(cat, ensure_ascii=False, separators=(",", ":")), encoding="utf8")
    print(
        f"Wrote {OUT_PATH}: stages={cat['stage_count']} chapters={cat['chapter_count']} "
        f"act_challenges={cat['act_challenge_count']} trial_stages={cat['trial_stage_count']} "
        f"rewards={len(cat['rewards'])}"
    )
