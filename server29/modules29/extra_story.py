"""Chronicles / Extra Story (6 lines, 107 stages: 69 story + 38 challenge), challenge mode, rewards & GM helpers."""
from copy import deepcopy
from pathlib import Path
import json

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "stage_extra_catalog.json"
_EXTRA_CATALOG = None

# LevelTrialData and AvatarTrialData from B29. The archived Chronicles
# catalog omits these 32 fixed teams. They have no personal or saved slots.
TRIAL_AVATARS = {
    1170: 604, 1185: 501, 1186: 502, 1188: 504, 1189: 501, 1190: 502,
    1191: 503, 1192: 504, 1217: 112, 1218: 311, 1219: 311,
}
_TRIAL_TEAMS = {
    214601: (1185,), 214602: (1185,), 214604: (1185,), 214606: (1186, 1189),
    214608: (1189,), 214609: (1190,), 214611: (1191,), 214612: (1188,), 214613: (1192,),
    **{sid: (1218,) for sid in (214801, 214802, 214803, 214805, 214810, 214814)},
    214804: (1219,),
    **{sid: (1217,) for sid in range(214901, 214907)},
    **{sid: (1170,) for sid in range(214841, 214851)},
}


def extra_catalog() -> dict:
    """Lazily load the full 2.9 Chronicles / Extra Story catalog."""
    global _EXTRA_CATALOG
    if _EXTRA_CATALOG is None:
        cat = json.loads(_CATALOG_PATH.read_text(encoding="utf8"))
        for sid, samples in _TRIAL_TEAMS.items():
            cat["stages"][str(sid)]["trial"] = {
                "avatarList": list(samples), "fakeAvatarID": 0, "allowedPlayerAvatar": 0,
            }
        _EXTRA_CATALOG = cat
    return _EXTRA_CATALOG


def extra_stage_config(stage_id: int):
    """Look up a Chronicles / Extra Story stage config by levelId."""
    return extra_catalog()["stages"].get(str(int(stage_id)))


def normalize_progress(state):
    """Restore completion flags and in-flight preset slots, never rewards or clears."""
    from modules29.battle_stage import main_clear
    stages = extra_catalog()["stages"]
    for saved in state.get("stages", ()):
        row = stages.get(str(saved.get("id")))
        if row:
            done = main_clear(saved, row)
            if done or "is_done" in saved:
                saved["is_done"] = done
    active = state.get("stage_runtime", {}).get("active") or {}
    samples = _TRIAL_TEAMS.get(active.get("stage_id"))
    if samples and active.get("avatar_ids") and not active.get("trial_ids"):
        # Before B29 R135 a valid preset sent in field 2 was saved as owned.
        # Keep the original start response, drops and transaction identity.
        if sorted(active["avatar_ids"]) == sorted(TRIAL_AVATARS[i] for i in samples):
            active.update(avatar_ids=[], trial_ids=list(samples))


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
    return missions_mail.grant_reward(state, spec, catalog, c)


def _cleared(saved, sid):
    from modules29 import battle_stage
    if not sid:
        return True
    meta = extra_stage_config(sid) or battle_stage.main_catalog()["stages"].get(str(sid))
    return bool(meta and sid in saved and battle_stage.main_clear(saved[sid], meta))


def _story_finished(saved, lid):
    return all(_cleared(saved, row["levelId"]) for row in extra_catalog()["stages"].values()
               if row["lineId"] == lid and not row["isChallenge"])


def live_chapters(state):
    """A chapter snapshot predating a real clear can omit the newly opened area."""
    if "extra_story_challenge_runtime" in state:
        return True
    rows = extra_catalog()["stages"]
    return any(str(r.get("id")) in rows and r.get("progress") for r in state.get("stages", ()))


def challenge_modes(state, *, saved=None, visible=None):
    """Project the sole B29 difficulty once the whole story is clear.

    The client needs the first challenge in 42 before it can switch modes.
    Reads do not bind equipment or change a player's explicit choice/reset.
    """
    from modules29 import local_modes
    runtime = state.get("extra_story_challenge_runtime", {})
    if not isinstance(runtime, dict):
        return {}
    modes = runtime.copy()
    if saved is None:
        saved = {r["id"]: r for r in state.get("stages", ())}
    cat = extra_catalog()
    for line in cat["lines"]:
        cid = line["challengeChapterId"]
        mode = cat["challenge_modes"].get(str(cid))
        if (not local_modes.unbound_challenge(state, cid) or not mode
                or state["main"]["level"] < line["challengeMinLv"]
                or not _cleared(saved, line["unlockStageId"]) or not _story_finished(saved, line["lineId"])):
            continue
        if visible is None:
            visible = local_modes.story_areas(state)
        initial = local_modes.challenge_initial(state, cid, visible=visible)
        if initial is not None:
            modes[str(cid)] = dict(initial, choose_difficulty=mode["difficulty"])
    return modes


def eligible_stage_ids(state: dict) -> set[int]:
    """Apply the line, chapter, area, challenge and immediate predecessor rules together."""
    from modules29 import local_modes
    cat = extra_catalog()
    saved = {int(row["id"]): row for row in state.get("stages", ())}
    level = int(state["main"]["level"])
    visible = local_modes.story_areas(state)
    modes = challenge_modes(state, saved=saved, visible=visible)
    lines = {line["lineId"] for line in cat["lines"] if _cleared(saved, line["unlockStageId"])}
    eligible = set()
    for row in cat["stages"].values():
        chapter = row["chapterId"]
        if row["lineId"] not in lines or level < row["unlockPlayerLevel"]:
            continue
        if row["areaId"] not in visible.get(chapter, ()):
            continue
        if row["isChallenge"]:
            selected = modes.get(str(chapter))
            if not isinstance(selected, dict) or selected.get("choose_difficulty") != row["difficulty"]:
                continue
        sid = row["levelId"]
        # Completed GM/legacy stages can be replayed without fabricating earlier clears.
        if _cleared(saved, sid) or all(_cleared(saved, p) for p in row["preLevelID"]):
            eligible.add(sid)
    return eligible


def project_extra_stages(state: dict) -> list[dict]:
    existing = {row["id"] for row in state.get("stages", ())}
    return [{"id": sid, "progress": 0} for sid in sorted(eligible_stage_ids(state) - existing)]


def can_settle(state, row, active):
    """A changed save must not turn an old start into a second first clear."""
    from modules29.battle_stage import main_clear
    sid = row["levelId"]
    if sid not in eligible_stage_ids(state):
        return False
    saved = next((s for s in state["stages"] if s["id"] == sid), {})
    first = not main_clear(saved, row)
    if active.get("first_clear", first) != first:
        return False
    if row.get("trial"):
        # Unrelated personal teams from legacy saves may abandon, never win.
        return not active.get("avatar_ids") and active.get("trial_ids") == row["trial"]["avatarList"]
    return not row["isChallenge"] or fits_area(state, row, active["avatar_ids"])


def fits_area(state, row, avatar_ids):
    """A lineup may reuse existing slots, including in overfull old saves."""
    cid = str(row["chapterId"])
    mode = extra_catalog()["challenge_modes"].get(cid)
    if not mode:
        return True
    chapter = state.get("extra_story_challenge_runtime", {}).get(cid, {})
    area = chapter.get("areas", {}).get(str(row["areaId"]), {})
    locked = set(area.get("avatar_ids", ()))
    return set(avatar_ids) <= locked or len(locked.union(avatar_ids)) <= mode["maxAvatarsPerArea"]


def challenge_equipment(state, avatar_ids):
    return {str(a["id"]): _equipment_snapshot(a) for a in state.get("avatars", ())
            if a["id"] in avatar_ids}


def record_challenge_clear(state: dict, stage_cfg: dict, avatar_ids: list[int], loadouts=None) -> None:
    """Lock avatars & their equipped gear in the challenge area after clearing a challenge stage."""
    if not stage_cfg.get("isChallenge"):
        return
    if not fits_area(state, stage_cfg, avatar_ids):
        raise ValueError("challenge area roster full")
    rt = state.setdefault("extra_story_challenge_runtime", {})
    ch_key = str(int(stage_cfg["chapterId"]))
    rec = rt.setdefault(ch_key, {"choose_difficulty": 1, "is_can_reset": True, "areas": {}})
    rec["choose_difficulty"] = max(1, int(rec.get("choose_difficulty", 1)))
    rec["is_can_reset"] = True
    state.setdefault("extra_story_state", {})["last_challenge_chapter"] = int(ch_key)
    area_key = str(int(stage_cfg["areaId"]))
    area = rec.setdefault("areas", {}).setdefault(area_key, {})
    for key in ("avatar_ids", "weapon_uids", "stigmata_uids"):
        area.setdefault(key, [])
    if loadouts is None:  # In-flight saves made before entry snapshots.
        loadouts = challenge_equipment(state, avatar_ids)
    for aid in avatar_ids:
        aid = int(aid)
        if aid <= 0:
            continue
        was_locked = aid in area["avatar_ids"]
        if not was_locked:
            area["avatar_ids"].append(aid)
        slots = loadouts.get(str(aid))
        if _valid_equipment(slots):
            # Old aggregate lists do not identify each avatar's gear. Never infer it.
            if not was_locked:
                area.setdefault("avatar_equipment", {})[str(aid)] = slots.copy()
            wuid = slots[0]
            if wuid > 0 and wuid not in area["weapon_uids"]:
                area["weapon_uids"].append(wuid)
            for suid in slots[1:]:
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
    """Encode 603 from the same choices as the live stage list."""
    rec = challenge_modes(state).get(str(int(chapter_id)))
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


def mode_updates(state, c, old_level, story_line=None):
    """Refresh a cached 603 when the story or the level gate is met last."""
    from modules29 import local_modes
    level = state["main"]["level"]
    packets = []
    for line in extra_catalog()["lines"]:
        cid = line["challengeChapterId"]
        if line["lineId"] != story_line and not old_level < line["challengeMinLv"] <= level:
            continue
        if local_modes.unbound_challenge(state, cid):
            payload = encode_challenge_mode_rsp(state, cid, c)
            if payload is not None and c.decode(payload).get(2) != [0]:
                packets.append((603, payload, 0))
    return tuple(packets)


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


def _forget_challenge_snapshot(state, cid):
    # A later reset must not resurrect a selection from a pre-runtime save.
    modes = state.get("local_snapshots", {}).get("extra_story_challenge_modes")
    if isinstance(modes, dict):
        modes.pop(str(cid), None)
    es = state.get("extra_story_state", {})
    if es.get("last_challenge_chapter") == cid:
        es.pop("last_challenge_chapter", None)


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
        return 605, c.field(1, 3) + c.field(2, cid) + c.field(3, diff), 3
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
        # A normal reset releases this lineup only. Later chapters depend
        # on these clears, and medals, first wins and daily use survive it.
        _forget_challenge_snapshot(state, cid)
        rt = state.setdefault("extra_story_challenge_runtime", {})
        # Preserve the release on disk. Eligibility controls what 42/603 advertise.
        rt[str(cid)] = {"choose_difficulty": diff, "is_can_reset": False, "areas": {}}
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


def _areas(state):
    for cid, chapter in state.get("extra_story_challenge_runtime", {}).items():
        for area in chapter.get("areas", {}).values():
            yield int(cid), area


def _valid_equipment(equip):
    return (isinstance(equip, list) and len(equip) == len(_EQUIP_FIELDS)
            and all(type(x) is int and x >= 0 for x in equip))


def _locked_equipment(state, requested=()):
    """The bind commands carry no chapter ID. Prefer the last played chapter,
    then the highest chapter on legacy saves. Never infer owners from UID lists.
    """
    latest = state.get("extra_story_state", {}).get("last_challenge_chapter")
    choices = {}
    for cid, area in _areas(state):
        for aid in area.get("avatar_ids", ()):
            aid = int(aid)
            if requested and aid not in requested:
                continue
            equip = area.get("avatar_equipment", {}).get(str(aid))
            chapters = choices.setdefault(aid, {})
            if not _valid_equipment(equip):
                continue
            if cid in chapters and chapters[cid] != equip:
                raise ValueError("conflicting snapshots within a chapter")
            chapters[cid] = equip
    if any(not chapters for chapters in choices.values()):
        raise ValueError("missing locked equipment snapshot")
    return {aid: chapters[latest if latest in chapters else max(chapters)]
            for aid, chapters in choices.items()}


def saved_loadouts(state):
    active = state.get("stage_runtime", {}).get("active") or {}
    yield from active.get("challenge_equipment", {}).items()
    for _, area in _areas(state):
        yield from area.get("avatar_equipment", {}).items()
    es = state.get("extra_story_state", {})
    if es.get("bind_equip_mode") == 1:
        yield from es.get("common_equipment", {}).items()


def bound_equipment_ids(state):
    # Destructive operations protect the union, even on aggregate-only saves
    # and when one avatar has several different, equally valid loadouts.
    ids = {uid for _, area in _areas(state) for key in ("weapon_uids", "stigmata_uids")
           for uid in area.get(key, ()) if type(uid) is int and uid > 0}
    for _, slots in saved_loadouts(state):
        if isinstance(slots, list):
            ids.update(uid for uid in slots if type(uid) is int and uid > 0)
    return ids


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
            snapshots = _locked_equipment(save.reload(), set(requested))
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
    valid = set(req) == {1} and len(req[1]) == 1 and type(req[1][0]) is int
    lid = req[1][0] if valid else 0

    def response(rc, reward=None):
        # JP 937 only defines FAIL=1, NOT_FINISH=2 and HAS_TAKEN=3.
        # 238's HAS_TAKEN=4 has no localized error for 937 and crashes the handler.
        payload = c.field(1, rc) + c.field(2, lid)
        if reward is not None:
            payload += c.field(3, reward)
        return 937, payload, rc

    cat = extra_catalog()
    line = next((x for x in cat["lines"] if int(x["lineId"]) == lid), None)
    if line is None:
        return response(1)
    with save.lock:
        state = deepcopy(save.reload())
        by_id = {int(r["id"]): r for r in state.get("stages", ())}
        if not _story_finished(by_id, lid):
            return response(2)
        es = state.setdefault("extra_story_state", {})
        taken = es.setdefault("taken_reward_line_ids", [])
        if lid in taken:
            return response(3)
        try:
            rw_wire = _grant_catalog_reward(state, int(line["storyFinishReward"]), catalog, c)
        except ValueError:
            return response(1)
        taken.append(lid)
        taken.sort()
        presets_gm.replace_state(save, state)
    return response(0, rw_wire)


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
                    es["common_equipment"] = {}
                common = es.get("common_equipment")
                if not isinstance(common, dict):
                    raise ValueError("missing common bindings")
                for aid in bindings:
                    # A later chapter can introduce new avatars while switched.
                    common.setdefault(str(aid), _equipment_snapshot(avatars[aid]))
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
            if any(not _valid_equipment(v) for v in targets.values()):
                raise ValueError("invalid bindings")
            if not mode:
                # Older clients could sell a common piece while switched.
                # Keep the current slot only for a missing instance, never
                # take equipment from another owner or mint a replacement.
                inventory = {key: {i["unique_id"] for i in state[key]} for key in ("weapons", "stigmata")}
                for aid, slots in targets.items():
                    current = _equipment_snapshot(avatars[aid])
                    for index, uid in enumerate(slots):
                        if uid and uid not in inventory["stigmata" if index else "weapons"]:
                            slots[index] = current[index]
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
            if not mode:
                es.pop("common_equipment", None)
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
    rt = challenge_modes(state, saved=by_id)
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
            cleared = _cleared(by_id, s["levelId"])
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
    if type(line_id) is not int:
        raise ValueError("missing challenge line")
    cat = extra_catalog()
    line = next((x for x in cat["lines"] if int(x["lineId"]) == int(line_id)), None)
    if line is None:
        raise ValueError(f"invalid extra story line: {line_id}")
    cc = int(line["challengeChapterId"])
    _forget_challenge_snapshot(state, cc)
    chal_sids = {int(s["levelId"]) for s in cat["stages"].values() if int(s["chapterId"]) == cc}
    state["stages"] = [r for r in state.get("stages", []) if int(r["id"]) not in chal_sids]
    state.setdefault("extra_story_challenge_runtime", {})[str(cc)] = {
        "choose_difficulty": 0, "is_can_reset": False, "areas": {},
    }
    return {"cleared_challenge_stages": len(chal_sids), "line_id": int(line_id)}


def gm_reset_extra_line(state: dict, line_id: int | None = None) -> dict:
    """Reset story + challenge stages, challenge locks & finish rewards for a line (or all 6 lines)."""
    cat = extra_catalog()
    valid_ids = {int(x["lineId"]) for x in cat["lines"]}
    if line_id is not None and int(line_id) not in valid_ids:
        raise ValueError(f"invalid extra story line: {line_id}")
    target_lines = [x for x in cat["lines"] if line_id is None or int(x["lineId"]) == int(line_id)]
    target_lids = {int(x["lineId"]) for x in target_lines}
    for line in target_lines:
        _forget_challenge_snapshot(state, int(line["challengeChapterId"]))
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
        if es.get("mission_progress") is None:
            es["mission_progress"] = {}
        for mid in mids:
            es["mission_progress"].pop(str(mid), None)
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
