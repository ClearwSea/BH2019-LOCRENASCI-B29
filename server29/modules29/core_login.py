"""Login responses and persisted account projections used by the bridge."""

from modules29 import resource_recovery

MAIN_TAGS = {
    "nickname": 2, "level": 3, "exp": 4, "hcoin": 5, "scoin": 6,
    "stamina": 7, "stamina_recover_left_time": 8, "stamina_recover_config_time": 9,
    "skill_point": 10, "skill_point_recover_left_time": 11,
    "skill_point_recover_config_time": 12, "skill_point_limit": 13,
    "equipment_size_limit": 14, "friends_point": 15, "self_desc": 16,
    "assistant_avatar_id": 19, "birthday": 21, "is_all": 28, "mcoin": 29,
}
EQUIPMENT_TAGS = {"unique_id": 1, "id": 2, "level": 3, "exp": 4, "is_protected": 5}
MATERIAL_TAGS = {"id": 1, "num": 2}
AVATAR_TAGS = {
    "id": 1, "star": 2, "level": 3, "exp": 4, "fragment": 5,
    "weapon_unique_id": 6, "stigmata_unique_id_1": 7, "stigmata_unique_id_2": 8,
    "stigmata_unique_id_3": 9, "touch_goodfeel": 11, "today_has_add_goodfeel": 12,
    "stage_goodfeel": 13, "dress_id": 15, "dorm_skill_point": 16,
}


def token(save, body, codec):
    request = codec.decode(body)
    state = save.reload()
    token = request.get(3, [b""])[0]
    if not token and not request.get(5, [b""])[0]:
        return 5, codec.field(1, 1), 1
    values = (0, state["uid"], state["token"], request.get(1, [0])[0], request.get(2, [b""])[0])
    return 5, b"".join(codec.field(tag, value) for tag, value in enumerate(values, 1)), 0


def login(save, body, codec):
    codec.decode(body)
    return 7, codec.field(1, 0) + codec.field(4, 0) + codec.field(6, "os"), 0


def main_data(save, body, codec):
    codec.decode(body)
    with save.lock:
        now = resource_recovery.clock()
        from modules29.onboarding import repair_guides, reconcile
        from modules29.story_missions import remember_earned, repair_rewards
        from modules29.battle_stage import story_exp_floor
        from modules29.home_full import recover_training
        state = save.reload(now=now)
        # Materialize legacy repairs on main sync, never on unrelated read-only requests.
        recovered = recover_training(state, int(now))
        catchup = story_exp_floor(state)
        recruited = reconcile(state)
        repaired = repair_rewards(state, codec)
        guides = repair_guides(state, codec)
        if remember_earned(state) or guides or repaired or recruited or catchup or recovered:
            save.commit()
        main = resource_recovery.project_main(state, now)
    if not main.get("birthday"):
        main["birthday"] = 19950101
    return 11, codec.field(1, 0) + codec.encode_record(main, MAIN_TAGS), 0


def avatar_data(save, body, codec):
    from modules29.core_skills import display_groups
    ids = codec.numeric_list(codec.decode(body), 1)
    response = bytearray(codec.field(1, 0))
    for avatar in save.select("avatars", ids):
        # Older saves can lack either value. The client still requires wire presence.
        row = {"touch_goodfeel": 0, "today_has_add_goodfeel": 0, "stage_goodfeel": 0, **avatar}
        payload = codec.encode_record(row, AVATAR_TAGS)
        for skill in display_groups(row):
            skill_payload = codec.field(1, skill["skill_id"])
            for sub_skill in skill.get("sub_skill_list", ()):
                nested = codec.encode_record(sub_skill, {"sub_skill_id": 1, "level": 2, "is_mask": 3})
                skill_payload += codec.field(2, nested)
            payload += codec.field(10, skill_payload)
        payload += b"".join(codec.field(14, dress) for dress in row.get("dress_list", []))
        if row.get("artifact"):
            from modules29.p9_growth import artifact_wire
            payload += codec.field(18, artifact_wire(row, codec))
        response.extend(codec.field(2, payload))
    if 0 in ids:
        response.extend(codec.field(3, 1))
    return 25, bytes(response), 0


def equipment_data(save, body, codec):
    request = codec.decode(body)
    selectors = {tag: codec.numeric_list(request, tag) for tag in (1, 2, 3)}
    state = save.reload()

    def selected(collection, tag, key):
        ids = set(selectors[tag])
        return (row for row in state[collection] if 0 in ids or row[key] in ids)

    response = bytearray(codec.field(1, 0))
    for tag, collection in ((1, "weapons"), (2, "stigmata")):
        for row in selected(collection, tag, "unique_id"):
            payload = codec.encode_record(row, EQUIPMENT_TAGS)
            if collection == "stigmata":
                from modules29.p9_growth import rune_wire
                for key, field in (("is_affix_identify", 6), ("slot_num", 8), ("refine_value", 11), ("promote_times", 12)):
                    if key in row:
                        payload += codec.field(field, int(row[key]))
                for key, field in (("rune_list", 9), ("wait_select_rune_list", 10)):
                    payload += b"".join(codec.field(field, rune_wire(rune, codec)) for rune in row.get(key, ()))
            response.extend(codec.field(tag + 1, payload))
    for material in selected("materials", 3, "id"):
        # JP merges material entries even for a full 27. Omitting the
        # last consumed unit leaves a phantom stack until relogin.
        if material["num"] >= 0:
            response.extend(codec.field(4, codec.encode_record(material, MATERIAL_TAGS)))
    mecha_sel = codec.numeric_list(request, 4)
    for mecha in state.get("mechas", ()):
        uid = int(mecha.get("unique_id", 0) or 0)
        mid = int(mecha.get("id", 0) or 0)
        if uid > 0 and mid > 0 and (not mecha_sel or 0 in mecha_sel or uid in mecha_sel):
            response.extend(codec.field(6, codec.field(1, uid) + codec.field(2, mid)))
    if all(0 in ids for ids in selectors.values()):
        response.extend(codec.field(5, 1))
    return 27, bytes(response), 0


def stage_data(save, body, codec, *, removed=()):
    ids = codec.numeric_list(codec.decode(body), 1)
    payload = bytearray(codec.field(1, 0))
    from contextlib import nullcontext
    from modules29 import battle_lab29, battle_stage, extra_story
    with getattr(save, "lock", nullcontext()):
        state = save.reload()
        if hasattr(save, "commit") and battle_stage.rollover_attempts(state):
            save.commit()
    eligible = extra_story.eligible_stage_ids(state)
    progress = battle_stage.MainProgress(state)
    stages = battle_stage.main_catalog()['stages']
    rows = []
    for row in state['stages']:
        sid = row['id']
        meta = stages.get(str(sid))
        if meta:
            if not progress.allows(meta):
                continue
            if 'challenge_index_list' in row:
                row = dict(row, challenge_index_list=sorted(progress.medals.get(sid, ())))
        elif sid not in eligible and extra_story.extra_stage_config(sid) is not None:
            continue
        rows.append(row)
    seen_ids = {int(r['id']) for r in rows}
    for proj in (
        *battle_stage.project_main_stages(state, progress),
        *({'id': sid, 'progress': 0} for sid in sorted(eligible - seen_ids)),
    ):
        pid = int(proj['id'])
        if pid not in seen_ids:
            seen_ids.add(pid)
            rows.append(proj)
    # JP merges stage rows even for is_all. Explicitly clear only formerly
    # present entries in the reset push. Future 41 reads remain eligibility-only.
    if removed:
        rows = [row for row in rows if row['id'] not in removed]
        rows.extend(dict(id=sid, progress=0, enter_times=0, reset_times=0, is_done=False)
                    for sid in sorted(removed))
    rows = [row for row in rows if row['id'] != battle_lab29.STAGE_ID]
    rows.append({'id': battle_lab29.STAGE_ID, 'progress': 0, 'enter_times': 0, 'reset_times': 0, 'is_done': False})
    for row in rows:
        if 0 not in ids and row['id'] not in ids:
            continue
        # Only fields present in the save are sent; tags come from proto.Stage.
        stage = codec.encode_record(row, {
            "id": 1, "progress": 2, "enter_times": 3, "reset_times": 4,
            "bonus_end_time": 6, "bonus_enter_times": 7, "bonus_total_times": 8,
            "min_stage_time": 9, "max_score": 10, "stamina_discount": 11,
            "total_score": 12, "mp_raid_pass_avatar_uid": 13,
            "mp_raid_weapon_uid": 14, "is_done": 16, "assist_enter_times": 17,
            "max_battle_score": 19, "max_rank": 20, "client_data": 21,
        })
        for name, tag in (("challenge_index_list", 5), ("mp_raid_stigmata_uid_set", 15),
                          ("backup_challenge_index_list", 18)):
            stage += b"".join(codec.field(tag, value) for value in row.get(name, ()))
        payload.extend(codec.field(2, stage))
    if 0 in ids:
        payload.extend(b"".join(codec.field(3, chapter) for chapter in battle_stage.completed_chapters(state)))
        payload.extend(codec.field(5, 1))
    return 42, bytes(payload), 0


def teams(save, body, codec):
    codec.decode(body)
    payload = bytearray(codec.field(1, 0))
    state = save.reload()
    for row in state["teams"]:
        team = codec.field(1, row["stage_type"])
        team += b"".join(codec.field(2, avatar_id) for avatar_id in row["avatar_ids"])
        payload.extend(codec.field(2, team))
    for row in state.get('custom_teams', []):
        team = codec.field(1, row['team_id'])
        if 'name' in row:
            team += codec.field(2, row['name'])
        team += b''.join(codec.field(3, avatar_id) for avatar_id in row['avatar_ids'])
        payload.extend(codec.field(3, team))
    return 48, bytes(payload), 0


def guides(save, body, codec):
    from modules29.onboarding import TEAM_GUIDE, team_prompt_unavailable
    codec.decode(body)
    # JP opens an empty one-time dialog on first recruitment unless 5002
    # is acknowledged before opening the roster. Suppress only that prompt
    # on the wire, without creating completion or reward receipts.
    state = save.reload()
    finished = state["finished_guides"]
    if 5002 not in finished:
        finished = [*finished, 5002]
    if TEAM_GUIDE not in finished and team_prompt_unavailable(state):
        finished = [*finished, TEAM_GUIDE]
    payload = codec.field(1, 0) + b"".join(
        codec.field(2, guide_id) for guide_id in finished
    )
    return 128, payload, 0


SNAPSHOTS = {
    10: main_data, 24: avatar_data, 26: equipment_data,
    41: stage_data, 47: teams, 127: guides,
}
