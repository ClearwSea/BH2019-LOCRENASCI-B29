"""Chronicles / Extra Story (6 lines, 107 stages: 69 story + 38 challenge), challenge mode, rewards & GM helpers."""
from copy import deepcopy
from pathlib import Path
import json

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "stage_extra_catalog.json"
_EXTRA_CATALOG = None


def extra_catalog() -> dict:
    """Lazily load the full 2.9 Chronicles / Extra Story catalog."""
    global _EXTRA_CATALOG
    if _EXTRA_CATALOG is None:
        _EXTRA_CATALOG = json.loads(_CATALOG_PATH.read_text(encoding="utf8"))
    return _EXTRA_CATALOG


def extra_stage_config(stage_id: int):
    """Look up a Chronicles / Extra Story stage config by levelId."""
    return extra_catalog()["stages"].get(str(int(stage_id)))


def _grant_catalog_reward(state: dict, reward_id: int, catalog, c) -> bytes:
    """Grant a RewardData entry from stage_extra_catalog.json safely and return wire bytes."""
    rw = extra_catalog()["rewards"].get(str(int(reward_id)))
    if not rw:
        raise ValueError("missing reward")
    return grant_spec(state, rw, catalog, c)


def grant_spec(state, rw, catalog, c):
    from modules29 import battle_stage, missions_mail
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
    return missions_mail.grant_earned(state, spec, catalog, c)


def eligible_stage_ids(state: dict) -> set[int]:
    """Apply the line, chapter, area, challenge and immediate predecessor rules together."""
    from modules29 import battle_stage, local_modes
    cat = extra_catalog()
    saved = {int(row["id"]): row for row in state.get("stages", ())}
    level = int(state["main"]["level"])
    visible = {row["chapter_id"]: {area["area_id"] for area in row["area_list"]}
               for row in local_modes.story(state)}
    runtime = state.get("extra_story_challenge_runtime") or {}

    def done(sid):
        if not sid:
            return True
        meta = cat["stages"].get(str(sid)) or battle_stage.main_catalog()["stages"].get(str(sid))
        return bool(meta and sid in saved and
                    int(saved[sid].get("progress", 0)) >= int(meta["maxProgress"]))

    lines = {line["lineId"] for line in cat["lines"] if done(line["unlockStageId"])}
    eligible = set()
    for row in cat["stages"].values():
        chapter = row["chapterId"]
        if row["lineId"] not in lines or level < row["unlockPlayerLevel"]:
            continue
        if row["areaId"] not in visible.get(chapter, ()):
            continue
        if row["isChallenge"]:
            selected = runtime.get(str(chapter)) if isinstance(runtime, dict) else None
            if not isinstance(selected, dict) or selected.get("choose_difficulty") != row["difficulty"]:
                continue
        sid = row["levelId"]
        # Completed GM/legacy stages can be replayed without fabricating earlier clears.
        if done(sid) or all(done(p) for p in row["preLevelID"]):
            eligible.add(sid)
    return eligible


def project_extra_stages(state: dict) -> list[dict]:
    existing = {row["id"] for row in state.get("stages", ())}
    return [{"id": sid, "progress": 0} for sid in sorted(eligible_stage_ids(state) - existing)]


def record_challenge_clear(state: dict, stage_cfg: dict, avatar_ids: list[int]) -> None:
    """Lock avatars & their equipped gear in the challenge area after clearing a challenge stage."""
    if not stage_cfg.get("isChallenge"):
        return
    rt = state.setdefault("extra_story_challenge_runtime", {})
    ch_key = str(int(stage_cfg["chapterId"]))
    rec = rt.setdefault(ch_key, {"choose_difficulty": 1, "is_can_reset": True, "areas": {}})
    rec["choose_difficulty"] = max(1, int(rec.get("choose_difficulty", 1)))
    rec["is_can_reset"] = True
    area_key = str(int(stage_cfg["areaId"]))
    area = rec.setdefault("areas", {}).setdefault(
        area_key, {"avatar_ids": [], "weapon_uids": [], "stigmata_uids": []}
    )
    av_by_id = {int(a["id"]): a for a in state.get("avatars", ())}
    for aid in avatar_ids:
        aid = int(aid)
        if aid <= 0:
            continue
        was_locked = aid in area["avatar_ids"]
        if not was_locked:
            area["avatar_ids"].append(aid)
        av = av_by_id.get(aid)
        if av:
            # Old aggregate lists do not identify each avatar's gear. Never infer it.
            if not was_locked:
                area.setdefault("avatar_equipment", {})[str(aid)] = _equipment_snapshot(av)
            wuid = int(av.get("weapon_unique_id", 0))
            if wuid > 0 and wuid not in area["weapon_uids"]:
                area["weapon_uids"].append(wuid)
            for k in ("stigmata_unique_id_1", "stigmata_unique_id_2", "stigmata_unique_id_3"):
                suid = int(av.get(k, 0))
                if suid > 0 and suid not in area["stigmata_uids"]:
                    area["stigmata_uids"].append(suid)


def extra_data_suffix(state: dict, c) -> bytes:
    """Encode optional tags 5 (taken_reward_line_id_list) & 6 (is_open_enhance) for 232 GetExtraStoryDataRsp."""
    es = state.get("extra_story_state")
    if not isinstance(es, dict):
        return b""
    out = bytearray()
    for lid in sorted({int(x) for x in es.get("taken_reward_line_ids", ()) if int(x) > 0}):
        out.extend(c.field(5, lid))
    if es.get("is_open_enhance"):
        out.extend(c.field(6, 1))
    return bytes(out)


def encode_challenge_mode_rsp(state: dict, chapter_id: int, c) -> bytes | None:
    """Encode 603 GetExtraStoryChallengeModeDataRsp from live extra_story_challenge_runtime if present."""
    rt = state.get("extra_story_challenge_runtime")
    if not isinstance(rt, dict):
        return None
    rec = rt.get(str(int(chapter_id)))
    if not isinstance(rec, dict) or type(rec.get("choose_difficulty")) is not int:
        return None
    diff = int(rec.get("choose_difficulty", 0))
    can_reset = 1 if rec.get("is_can_reset") else 0
    out = bytearray(c.field(1, 0) + c.field(2, diff) + c.field(3, can_reset))
    areas = rec.get("areas")
    if isinstance(areas, dict):
        for area_id_str, area in sorted(areas.items(), key=lambda kv: int(kv[0])):
            aid = int(area_id_str)
            ap = bytearray(c.field(1, aid))
            for av_id in area.get("avatar_ids", ()):
                av_wire = c.field(1, int(av_id)) + c.field(2, 100) + c.field(3, 0) + c.field(4, 0) + c.field(5, 0)
                ap.extend(c.field(2, av_wire))
            for wuid in area.get("weapon_uids", ()):
                ap.extend(c.field(3, int(wuid)))
            for suid in area.get("stigmata_uids", ()):
                ap.extend(c.field(4, int(suid)))
            out.extend(c.field(4, bytes(ap)))
    out.extend(c.field(5, int(chapter_id)))
    return bytes(out)


def get_achieve_data(save, body, c, catalog):
    """235 GetExtraStoryAchieveDataReq -> 236 GetExtraStoryAchieveDataRsp."""
    req = c.decode(body)
    if set(req) != {1} or any(len(v) != 1 or type(v[0]) is not int for v in req.values()):
        return 236, c.field(1, 1), 1
    cid = int(req.get(1, [0])[0])
    state = save.reload()
    from modules29 import chronicle_missions
    if not any(g["chapterId"] == cid for g in extra_catalog()["achieve_groups"]):
        return 236, c.field(1, 2), 2
    out = bytearray(c.field(1, 0))
    for g in extra_catalog()["achieve_groups"]:
        if int(g["chapterId"]) != cid:
            continue
        gid = int(g["groupId"])
        out.extend(c.field(2, c.field(1, gid) + c.field(2, int(chronicle_missions.taken(state, g)))))
    return 236, bytes(out), 0


def get_achieve_reward(save, body, c, catalog):
    """237 GetExtraStoryAchieveRewardReq -> 238 GetExtraStoryAchieveRewardRsp."""
    from modules29 import presets_gm

    req = c.decode(body)
    if set(req) != {1} or any(len(v) != 1 or type(v[0]) is not int for v in req.values()):
        return 238, c.field(1, 1), 1
    aid = int(req.get(1, [0])[0])
    grp = next((g for g in extra_catalog()["achieve_groups"] if int(g["groupId"]) == aid), None)
    if grp is None or not grp["rewardId"]:
        return 238, c.field(1, 2) + c.field(2, aid), 2
    with save.lock:
        state = deepcopy(save.reload())
        es = state.setdefault("extra_story_state", {})
        taken = es.setdefault("taken_achieve_ids", [])
        from modules29 import chronicle_missions
        if chronicle_missions.taken(state, grp):
            return 238, c.field(1, 4) + c.field(2, aid), 4
        if not chronicle_missions.complete(state, aid):
            return 238, c.field(1, 3) + c.field(2, aid), 3
        try:
            rw_wire = _grant_catalog_reward(state, int(grp["rewardId"]), catalog, c)
        except ValueError:
            return 238, c.field(1, 2) + c.field(2, aid), 2
        taken.append(aid)
        taken.sort()
        presets_gm.replace_state(save, state)
    out = c.field(1, 0) + c.field(2, aid)
    if rw_wire:
        out += c.field(3, rw_wire)
    return 238, out, 0


def reset_challenge_mode(save, body, c, catalog):
    """604 ResetExtraStoryChallengeModeReq -> 605 ResetExtraStoryChallengeModeRsp."""
    req = c.decode(body)
    if set(req) != {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in req.values()):
        return 605, c.field(1, 1), 1
    cid = int(req.get(1, [0])[0])
    diff = int(req.get(2, [0])[0])
    cat = extra_catalog()
    mode = cat["challenge_modes"].get(str(cid))
    if not mode:
        return 605, c.field(1, 2) + c.field(2, cid) + c.field(3, diff), 2
    with save.lock:
        state = save.reload()
        if diff not in (0, mode["difficulty"]):
            return 605, c.field(1, 5), 5
        line = next(x for x in cat["lines"] if x["challengeChapterId"] == cid)
        if state["main"]["level"] < max(mode["unlockTeamLv"], line["challengeMinLv"]):
            return 605, c.field(1, 6), 6
        selected = state.get("extra_story_challenge_runtime", {}).get(str(cid), {})
        active = state.get("stage_runtime", {}).get("active") or {}
        if (extra_stage_config(active.get("stage_id", 0)) or {}).get("chapterId") == cid:
            return 605, c.field(1, 1), 1
        if diff and selected.get("choose_difficulty") == diff:
            return 605, c.field(1, 0) + c.field(2, cid) + c.field(3, diff), 0
        if not diff and not selected.get("is_can_reset"):
            return 605, c.field(1, 4), 4
        chal_sids = {int(s["levelId"]) for s in cat["stages"].values() if int(s["chapterId"]) == cid}
        if not diff:
            state["stages"] = [r for r in state.get("stages", []) if int(r["id"]) not in chal_sids]
        rt = state.setdefault("extra_story_challenge_runtime", {})
        if diff > 0:
            rt[str(cid)] = {"choose_difficulty": diff, "is_can_reset": False, "areas": {}}
        else:
            rt.pop(str(cid), None)
        save.commit()
    return 605, c.field(1, 0) + c.field(2, cid) + c.field(3, diff), 0


def take_challenge_chapter_reward(save, body, c, catalog):
    """907 TakeExtraStoryChallengeModeChapterRewardReq -> 908 TakeExtraStoryChallengeModeChapterRewardRsp."""
    from modules29 import presets_gm

    req = c.decode(body)
    if set(req) != {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in req.values()):
        return 908, c.field(1, 1), 1
    cid = int(req.get(1, [0])[0])
    diff = int(req.get(2, [1])[0])
    grp = next(
        (g for g in extra_catalog()["achieve_groups"]
         if int(g["chapterId"]) == cid and int(g["difficulty"]) == diff and int(g["rewardId"]) > 0),
        None,
    )
    if grp is None:
        return 908, c.field(1, 2), 2
    key = f"{cid}:{diff}"
    with save.lock:
        state = deepcopy(save.reload())
        es = state.setdefault("extra_story_state", {})
        taken = es.setdefault("taken_challenge_chapter_rewards", [])
        from modules29 import chronicle_missions
        if chronicle_missions.taken(state, grp):
            return 908, c.field(1, 6), 6
        if not chronicle_missions.complete(state, grp["groupId"]):
            return 908, c.field(1, 5), 5
        try:
            rw_wire = _grant_catalog_reward(state, int(grp["rewardId"]), catalog, c)
        except ValueError:
            return 908, c.field(1, 2), 2
        taken.append(key)
        presets_gm.replace_state(save, state)
    out = c.field(1, 0)
    if rw_wire:
        out += c.field(2, rw_wire)
    return 908, out, 0


_EQUIP_FIELDS = ("weapon_unique_id", "stigmata_unique_id_1", "stigmata_unique_id_2", "stigmata_unique_id_3")


def _equipment_snapshot(avatar):
    return [int(avatar.get(field, 0) or 0) for field in _EQUIP_FIELDS]


def _locked_equipment(state):
    """Collect authoritative per-avatar snapshots; reject ambiguous legacy locks."""
    snapshots = {}
    for chapter in state.get("extra_story_challenge_runtime", {}).values():
        for area in chapter.get("areas", {}).values():
            records = area.get("avatar_equipment", {})
            for aid in area.get("avatar_ids", []):
                aid = int(aid)
                equip = records.get(str(aid))
                if not isinstance(equip, list) or len(equip) != 4 or any(type(x) is not int or x < 0 for x in equip):
                    raise ValueError("missing locked equipment snapshot")
                if aid in snapshots and snapshots[aid] != equip:
                    raise ValueError("conflicting locked equipment snapshots")
                snapshots[aid] = equip
    return snapshots


def get_avatar_bind_equip(save, body, c, catalog):
    """909/910 Query stored challenge-mode bindings for the requested avatars."""
    try:
        req = c.decode(body)
        if set(req) - {1}:
            raise ValueError("invalid request")
        requested = c.numeric_list(req, 1)
        if any(a <= 0 for a in requested):
            raise ValueError("invalid avatar")
        with save.lock:
            snapshots = _locked_equipment(save.reload())
        if requested and any(a not in snapshots for a in requested):
            raise ValueError("missing snapshot")
        out = bytearray(c.field(1, 0))
        for aid in sorted(set(requested) if requested else snapshots):
            equip = snapshots[aid]
            entry = c.field(1, aid) + c.field(2, equip[0])
            for uid in equip[1:]:
                entry += c.field(3, uid)
            out.extend(c.field(2, entry))
        return 910, bytes(out), 0
    except (ValueError, TypeError):
        return 910, c.field(1, 1), 1


def take_line_story_finish_reward(save, body, c, catalog):
    """936 TakeExtraStoryLineStoryFinishRewardReq -> 937 TakeExtraStoryLineStoryFinishRewardRsp."""
    from modules29 import presets_gm

    req = c.decode(body)
    lid = int(req.get(1, [0])[0])
    cat = extra_catalog()
    line = next((x for x in cat["lines"] if int(x["lineId"]) == lid), None)
    if line is None:
        return 937, c.field(1, 2) + c.field(2, lid), 2
    with save.lock:
        state = deepcopy(save.reload())
        by_id = {int(r["id"]): r for r in state.get("stages", ())}
        story_stages = [s for s in cat["stages"].values() if int(s["lineId"]) == lid and not s["isChallenge"]]
        if any(
            by_id.get(int(s["levelId"])) is None
            or int(by_id[int(s["levelId"])].get("progress", 0)) < int(s["maxProgress"])
            for s in story_stages
        ):
            return 937, c.field(1, 3) + c.field(2, lid), 3
        es = state.setdefault("extra_story_state", {})
        taken = es.setdefault("taken_reward_line_ids", [])
        if lid in taken:
            return 937, c.field(1, 4) + c.field(2, lid), 4
        try:
            rw_wire = _grant_catalog_reward(state, int(line["storyFinishReward"]), catalog, c)
        except ValueError:
            return 937, c.field(1, 2) + c.field(2, lid), 2
        taken.append(lid)
        taken.sort()
        presets_gm.replace_state(save, state)
    out = c.field(1, 0) + c.field(2, lid)
    if rw_wire:
        out += c.field(3, rw_wire)
    return 937, out, 0


def check_locked_bind_equip(save, body, c, catalog):
    """1101/1102 Report whether stored challenge bindings differ from current equipment."""
    try:
        if c.decode(body):
            raise ValueError("invalid request")
        with save.lock:
            state = save.reload()
            bindings = _locked_equipment(state)
            avatars = {int(a["id"]): a for a in state.get("avatars", [])}
            if any(aid not in avatars for aid in bindings):
                raise ValueError("missing avatar")
            need = any(_equipment_snapshot(avatars[aid]) != equip for aid, equip in bindings.items())
        return 1102, c.field(1, 0) + c.field(2, int(need)), 0
    except (ValueError, TypeError, KeyError):
        return 1102, c.field(1, 1), 1


def switch_locked_bind_equip(save, body, c, catalog):
    """1103/1104 Atomically switch between saved common and challenge bindings."""
    from modules29 import avatar_equip, presets_gm
    try:
        req = c.decode(body)
        if set(req) - {1} or len(req.get(1, [])) > 1:
            raise ValueError("invalid request")
        mode = req.get(1, [0])[0]
        if type(mode) is not int or mode not in (0, 1):
            raise ValueError("invalid mode")
        with save.lock:
            state = deepcopy(save.reload())
            es = state.setdefault("extra_story_state", {})
            current_mode = es.get("bind_equip_mode", 0)
            if current_mode not in (0, 1):
                raise ValueError("invalid saved mode")
            avatars = {int(a["id"]): a for a in state.get("avatars", [])}
            if mode == 1:
                bindings = _locked_equipment(state)
                if not bindings:
                    raise ValueError("missing challenge bindings")
                targets = bindings
                if current_mode == 0:
                    if any(aid not in avatars for aid in bindings):
                        raise ValueError("missing avatar")
                    es["common_equipment"] = {str(aid): _equipment_snapshot(avatars[aid]) for aid in bindings}
                elif any(str(aid) not in es.get("common_equipment", {}) for aid in bindings):
                    raise ValueError("missing common bindings")
            elif current_mode == 1:
                # Common bindings survive a challenge reset even when lock records no longer exist.
                common = es.get("common_equipment")
                if not isinstance(common, dict) or not common:
                    raise ValueError("missing common bindings")
                targets = {int(aid): equip for aid, equip in common.items()}
            else:
                return 1104, c.field(1, 0) + c.field(2, 0) + c.field(3, mode), 0
            if any(aid not in avatars for aid in targets):
                raise ValueError("missing avatar")
            if any(not isinstance(v, list) or len(v) != 4 or any(type(x) is not int or x < 0 for x in v) for v in targets.values()):
                raise ValueError("invalid bindings")
            changed = sum(_equipment_snapshot(avatars[aid]) != equip for aid, equip in targets.items())
            for aid, equip in targets.items():
                for field, uid in zip(_EQUIP_FIELDS, equip):
                    avatars[aid][field] = uid
            # Check existence, slot compatibility, cost and ownership after all changes,
            # so valid swaps within the selected avatars are considered together.
            for aid, equip in targets.items():
                for slot, uid in enumerate(equip, 1):
                    if avatar_equip.validate_slot(state, avatars[aid], slot, uid, catalog["records"]) != 0:
                        raise ValueError("equipment conflict or missing item")
            es["bind_equip_mode"] = mode
            presets_gm.replace_state(save, state)
        return 1104, c.field(1, 0) + c.field(2, changed) + c.field(3, mode), 0
    except (ValueError, TypeError, KeyError, StopIteration):
        return 1104, c.field(1, 1), 1


def switch_enhance(save, body, c, catalog):
    """1224 SwitchExtraStoryLineEnhanceReq -> 1225 SwitchExtraStoryLineEnhanceRsp."""
    c.decode(body)
    with save.lock:
        state = save.reload()
        es = state.setdefault("extra_story_state", {})
        new_val = not bool(es.get("is_open_enhance"))
        es["is_open_enhance"] = new_val
        save.commit()
    return 1225, c.field(1, 0) + c.field(2, 1 if new_val else 0), 0


# ---------------------------------------------------------------------------
# GM Helpers for Chronicles / Extra Story
# ---------------------------------------------------------------------------

def gm_describe_extra_story(state: dict) -> dict:
    """Summarize per-line Chronicles story & challenge progress for the GM tab."""
    cat = extra_catalog()
    by_id = {int(r["id"]): r for r in state.get("stages", ())}
    rt = state.get("extra_story_challenge_runtime")
    rt = rt if isinstance(rt, dict) else {}
    es = state.get("extra_story_state")
    es = es if isinstance(es, dict) else {}
    taken_lines = set(int(x) for x in es.get("taken_reward_line_ids", ()))

    total_stages = cleared_stages = total_stars = earned_stars = 0
    lines_out = []
    for ln in cat["lines"]:
        lid = int(ln["lineId"])
        st_rows = [s for s in cat["stages"].values() if int(s["lineId"]) == lid]
        s_tot = s_clr = s_st_tot = s_st_earn = 0
        c_tot = c_clr = c_st_tot = c_st_earn = 0
        for s in st_rows:
            stars_max = int(s.get("challengeCount", 3))
            row = by_id.get(int(s["levelId"]))
            cleared = row is not None and int(row.get("progress", 0)) >= int(s["maxProgress"])
            stars = len({int(x) for x in row.get("challenge_index_list", ()) if 0 <= int(x) < stars_max}) if row else 0
            if s["isChallenge"]:
                c_tot += 1
                c_st_tot += stars_max
                if cleared:
                    c_clr += 1
                c_st_earn += stars
            else:
                s_tot += 1
                s_st_tot += stars_max
                if cleared:
                    s_clr += 1
                s_st_earn += stars
        total_stages += s_tot + c_tot
        cleared_stages += s_clr + c_clr
        total_stars += s_st_tot + c_st_tot
        earned_stars += s_st_earn + c_st_earn

        ch_rec = rt.get(str(ln["challengeChapterId"]))
        locked_avatars = 0
        chal_diff = 0
        if isinstance(ch_rec, dict):
            chal_diff = int(ch_rec.get("choose_difficulty", 0))
            for area in (ch_rec.get("areas") or {}).values():
                locked_avatars += len(area.get("avatar_ids", ()))

        full_line = (s_clr == s_tot and c_clr == c_tot and (s_st_earn + c_st_earn) == (s_st_tot + c_st_tot))
        lines_out.append({
            "id": lid,
            "name": ln["name"],
            "cover": ln["cover"],
            "story_chapter_id": ln["storyChapterId"],
            "challenge_chapter_id": ln["challengeChapterId"],
            "story_total": s_tot,
            "story_cleared": s_clr,
            "story_stars_total": s_st_tot,
            "story_stars_earned": s_st_earn,
            "challenge_total": c_tot,
            "challenge_cleared": c_clr,
            "challenge_stars_total": c_st_tot,
            "challenge_stars_earned": c_st_earn,
            "challenge_difficulty": chal_diff,
            "locked_avatars": locked_avatars,
            "story_finish_claimed": lid in taken_lines,
            "full_cleared": full_line,
        })

    return {
        "total_stages": total_stages,
        "cleared_stages": cleared_stages,
        "total_stars": total_stars,
        "earned_stars": earned_stars,
        "all_cleared_full_stars": all(x["full_cleared"] for x in lines_out),
        "lines": lines_out,
    }


def gm_unlock_extra_line(state: dict, line_id: int | None = None) -> dict:
    """Unlock and full-star a single Chronicles line (1..6) or all 6 lines (line_id=None)."""
    cat = extra_catalog()
    valid_ids = {int(x["lineId"]) for x in cat["lines"]}
    if line_id is not None and int(line_id) not in valid_ids:
        raise ValueError(f"invalid extra story line: {line_id}")
    target_lines = [x for x in cat["lines"] if line_id is None or int(x["lineId"]) == int(line_id)]
    target_lids = {int(x["lineId"]) for x in target_lines}

    by_id = {int(r["id"]): r for r in state.setdefault("stages", [])}
    updated = 0
    for s in cat["stages"].values():
        if int(s["lineId"]) not in target_lids:
            continue
        sid = int(s["levelId"])
        want_stars = list(range(int(s.get("challengeCount", 3))))
        max_prog = int(s["maxProgress"])
        row = by_id.get(sid)
        if row is None:
            row = {"id": sid, "progress": max_prog, "is_done": True, "challenge_index_list": want_stars}
            state["stages"].append(row)
            by_id[sid] = row
            updated += 1
        else:
            row["progress"] = max_prog
            row["is_done"] = True
            row["challenge_index_list"] = want_stars
            updated += 1

    rt = state.setdefault("extra_story_challenge_runtime", {})
    es = state.setdefault("extra_story_state", {})
    taken_lines = set(int(x) for x in es.get("taken_reward_line_ids", ()))
    for ln in target_lines:
        ckey = str(int(ln["challengeChapterId"]))
        rec = rt.setdefault(ckey, {"choose_difficulty": 1, "is_can_reset": True, "areas": {}})
        rec["choose_difficulty"] = max(1, int(rec.get("choose_difficulty", 1)))
        rec["is_can_reset"] = True
        taken_lines.add(int(ln["lineId"]))
    es["taken_reward_line_ids"] = sorted(taken_lines)
    return {"updated_stages": updated, "lines": sorted(target_lids)}


def gm_reset_extra_challenge(state: dict, line_id: int) -> dict:
    """Reset only the challenge mode stages & avatar locks of a Chronicles line."""
    cat = extra_catalog()
    line = next((x for x in cat["lines"] if int(x["lineId"]) == int(line_id)), None)
    if line is None:
        raise ValueError(f"invalid extra story line: {line_id}")
    cc = int(line["challengeChapterId"])
    chal_sids = {int(s["levelId"]) for s in cat["stages"].values() if int(s["chapterId"]) == cc}
    state["stages"] = [r for r in state.get("stages", []) if int(r["id"]) not in chal_sids]
    rt = state.get("extra_story_challenge_runtime")
    if isinstance(rt, dict):
        rt.pop(str(cc), None)
    return {"cleared_challenge_stages": len(chal_sids), "line_id": int(line_id)}


def gm_reset_extra_line(state: dict, line_id: int | None = None) -> dict:
    """Reset story + challenge stages, challenge locks & finish rewards for a line (or all 6 lines)."""
    cat = extra_catalog()
    valid_ids = {int(x["lineId"]) for x in cat["lines"]}
    if line_id is not None and int(line_id) not in valid_ids:
        raise ValueError(f"invalid extra story line: {line_id}")
    target_lines = [x for x in cat["lines"] if line_id is None or int(x["lineId"]) == int(line_id)]
    target_lids = {int(x["lineId"]) for x in target_lines}
    target_sids = {int(s["levelId"]) for s in cat["stages"].values() if int(s["lineId"]) in target_lids}
    state["stages"] = [r for r in state.get("stages", []) if int(r["id"]) not in target_sids]
    rt = state.get("extra_story_challenge_runtime")
    if isinstance(rt, dict):
        for ln in target_lines:
            rt.pop(str(int(ln["challengeChapterId"])), None)
    es = state.get("extra_story_state")
    if isinstance(es, dict):
        es["taken_reward_line_ids"] = [
            int(x) for x in es.get("taken_reward_line_ids", ()) if int(x) not in target_lids
        ]
        target_cids = {int(ln["storyChapterId"]) for ln in target_lines} | {
            int(ln["challengeChapterId"]) for ln in target_lines
        }
        target_aids = {
            int(g["groupId"]) for g in cat["achieve_groups"] if int(g["chapterId"]) in target_cids
        }
        from modules29 import chronicle_missions
        mids = {mid for mid, row in chronicle_missions.ROWS.items() if row["group"] in target_aids}
        for mid in mids:
            es.get("mission_progress", {}).pop(str(mid), None)
        if "mission_claims" in state:
            state["mission_claims"] = [mid for mid in state["mission_claims"] if mid not in mids]
        if "taken_achieve_ids" in es:
            es["taken_achieve_ids"] = [
                int(x) for x in es.get("taken_achieve_ids", ()) if int(x) not in target_aids
            ]
        if "taken_challenge_chapter_rewards" in es:
            es["taken_challenge_chapter_rewards"] = [
                k for k in es.get("taken_challenge_chapter_rewards", ())
                if int(str(k).split(":")[0]) not in target_cids
            ]
    return {"cleared_stages": len(target_sids), "lines": sorted(target_lids)}
