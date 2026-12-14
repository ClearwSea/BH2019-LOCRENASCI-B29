"""Generate complete 2.9 Chronicles / Extra Story catalog (6 lines, 107 stages, challenge modes, rewards)."""
import json
import sys
import dev_paths29
from pathlib import Path

sys.path.insert(0, str(dev_paths29.REFERENCE / 'packages'))
import UnityPy

SOURCE = dev_paths29.REFERENCE / 'v29-excel.cab'
OUT = Path(__file__).resolve().parent / "fixtures" / "stage_extra_catalog.json"

LINE_NAMES = {
    1: "永世回忆篇",
    2: "轩辕篇",
    3: "蚩尤篇",
    4: "抉择梦境",
    5: "卡莲幻想VII",
    6: "遗忘之人",
}


def main():
    want = {
        "ExtraStoryLine",
        "ExtraStoryChapter",
        "ExtraStoryArea",
        "ExtraStoryAct",
        "ExtraStoryChallengeMode",
        "ExtraStoryAchieveGroup",
        "StageData_Main",
        "RewardData",
    }
    tables = {}
    for obj in UnityPy.load(str(SOURCE)).objects:
        if obj.type.name == "MonoBehaviour" and obj.peek_name() in want:
            t = obj.read_typetree()
            tables[t["m_Name"]] = t["itemList"]
    missing = want - set(tables)
    if missing:
        raise ValueError(f"missing tables: {missing}")

    ch_meta = {int(r["chapterId"]): r for r in tables["ExtraStoryChapter"]}
    area_to_ch = {int(r["areaId"]): int(r["chapterId"]) for r in tables["ExtraStoryArea"]}
    stage_by_id = {int(r["levelId"]): r for r in tables["StageData_Main"]}
    reward_by_id = {int(r["RewardID"]): r for r in tables["RewardData"]}

    lines = []
    ch_to_line = {}
    for ln in sorted(tables["ExtraStoryLine"], key=lambda x: int(x["storyLineId"])):
        lid = int(ln["storyLineId"])
        sc = int(ln["storyChapterId"])
        cc = int(ln["challengeChapterId"])
        ch_to_line[sc] = (lid, False)
        ch_to_line[cc] = (lid, True)
        lines.append({
            "lineId": lid,
            "name": LINE_NAMES.get(lid, f"编年史 {lid}"),
            "storyChapterId": sc,
            "challengeChapterId": cc,
            "storyMinLv": int(ch_meta.get(sc, {}).get("minPlayerLevel", 20)),
            "challengeMinLv": int(ch_meta.get(cc, {}).get("minPlayerLevel", 30)),
            "unlockStageId": int(ln.get("unlockStageId", 0)),
            "storyFinishReward": int(ln.get("storyFinshReward", 0)),
            "enhanceUnlockLevel": int(ln.get("EnhanceUnlockLevel", 50)),
            "cover": f"prototype-assets/spriteoutput/chaptercover/exline/picexlinecover0{lid}.png",
        })

    stages = {}
    referenced_rewards = {ln["storyFinishReward"] for ln in lines if ln["storyFinishReward"] > 0}
    for act in tables["ExtraStoryAct"]:
        aid = int(act["actId"])
        area_id = int(act["areaId"])
        cid = area_to_ch.get(area_id)
        if cid not in ch_to_line:
            continue
        lid, is_chal = ch_to_line[cid]
        for sid_raw in act.get("stageIdList", ()):
            sid = int(sid_raw)
            row = stage_by_id.get(sid)
            if row is None:
                continue
            ch_list = row.get("challengeList") or []
            stages[str(sid)] = {
                "levelId": sid,
                "chapterId": cid,
                "actId": aid,
                "areaId": area_id,
                "lineId": lid,
                "isChallenge": is_chal,
                "difficulty": int(row.get("difficulty", 1)),
                "type": int(row.get("type", 7)),
                "enterTimes": int(row.get("enterTimes", 0)),
                "resetType": int(row.get("resetType", 0)),
                "resetCostType": int(row.get("resetCostType", 0)),
                "resetTimes": int(row.get("resetTimes", 0)),
                "staminaCost": int(row.get("staminaCost", 0)),
                "playerExpReward": int(row.get("playerExpReward", 0)),
                "avatarExpReward": int(row.get("avatarExpReward", 0)),
                "scoinReward": int(row.get("scoinReward", 0)),
                "maxAvatarExpReward": int(row.get("maxAvatarExpReward", 0)),
                "maxScoinReward": int(row.get("maxScoinReward", 0)),
                "maxProgress": max(1, int(row.get("maxProgress", 1))),
                "unlockPlayerLevel": int(row.get("unlockPlayerLevel", 1)),
                "unlockStarNum": int(row.get("unlockStarNum", 0)),
                "preLevelID": [int(x) for x in (row.get("preLevelID") or ()) if int(x) > 0],
                "challengeCount": len(ch_list) if ch_list else 3,
                "challengeHCoin": int(row.get("challengeHCoin", 5)),
            }

    challenge_modes = {}
    for cm in tables["ExtraStoryChallengeMode"]:
        cid = int(cm["chapterId"])
        challenge_modes[str(cid)] = {
            "chapterId": cid,
            "difficulty": int(cm.get("difficulty", 1)),
            "unlockTeamLv": int(cm.get("unlockTeamLv", 20)),
            "firstAreaID": int(cm.get("firstAreaID", 0)),
            "areaList": [int(x) for x in (cm.get("areaList") or ())],
            "maxAvatarsPerArea": int(cm.get("MaxAvatarNumberPerArea", 3)),
        }

    achieve_groups = []
    for g in tables["ExtraStoryAchieveGroup"]:
        cid = int(g.get("chapterID", 0))
        if cid not in ch_to_line:
            continue
        rid = int(g.get("rewardID", 0))
        if rid > 0:
            referenced_rewards.add(rid)
        achieve_groups.append({
            "groupId": int(g["groupID"]),
            "chapterId": cid,
            "areaId": int(g.get("areaID", 0)),
            "difficulty": int(g.get("difficulty", 0)),
            "groupType": int(g.get("groupType", 0)),
            "rewardId": rid,
        })

    rewards = {}
    for rid in sorted(referenced_rewards):
        rw = reward_by_id.get(rid)
        if not rw:
            continue
        items = []
        for idx in range(1, 7):
            iid = int(rw.get(f"RewardItem{idx}ID", 0))
            num = int(rw.get(f"RewardItem{idx}Num", 0))
            if iid > 0 and num > 0:
                items.append({"id": iid, "num": num})
        rewards[str(rid)] = {
            "exp": int(rw.get("RewardExp", 0)),
            "scoin": int(rw.get("RewardSCoin", 0)),
            "hcoin": int(rw.get("RewardHCoin", 0)),
            "stamina": int(rw.get("RewardStamina", 0)),
            "friends_point": int(rw.get("RewardFriendsPoint", 0)),
            "items": items,
        }

    catalog = {
        "lines": lines,
        "stages": stages,
        "challenge_modes": challenge_modes,
        "achieve_groups": achieve_groups,
        "rewards": rewards,
    }
    OUT.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    story_cnt = sum(1 for s in stages.values() if not s["isChallenge"])
    chal_cnt = sum(1 for s in stages.values() if s["isChallenge"])
    print(f"Wrote {OUT}: {len(lines)} lines, {len(stages)} stages ({story_cnt} story + {chal_cnt} challenge), {len(challenge_modes)} challenge_modes, {len(achieve_groups)} achieve_groups, {len(rewards)} rewards")


if __name__ == "__main__":
    main()
