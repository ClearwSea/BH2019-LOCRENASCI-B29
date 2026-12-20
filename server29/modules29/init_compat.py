"""Initial compatibility requests and explicit unsupported states."""

import time

from modules29.battle_stage import settlement_stage
from modules29 import entry_snapshots, extra_story, local_modes, resource_recovery

EMPTY_SNAPSHOTS = {
    125: ("weekday_activities", 126, 3),
    231: ("extra_story_chapters", 232, None),
    364: ("goback_activities", 365, None), 553: ("clear_stage_activities", 554, None),
    572: ("login_activities", 573, None),
    876: ("stage_drop_limit_activities", 877, None),
    1105: ("rank_schedules", 1106, None), 
    1637: ("card_products", 1638, None),
}
# Verified JP 2.9 read-only Bridge/Home-return queries (req_cmd -> (rsp_cmd, retcode, flag_tag)).
# Returning immediate offline-safe responses prevents the 3-4s LoadingWheel timeout on Bridge return.
BRIDGE_COMPAT_RESPONSES = {
    70: (71, 0, None),    # GetAskAddFriendListRsp (SUCC)
    100: (101, 0, None),  # GetAssistantFrozenListRsp (SUCC)
    104: (105, 0, None),  # GetHasGotItemIdListRsp (SUCC)
    223: (224, 0, None),  # GetInviteFriendRsp (SUCC)
    225: (226, 0, None),  # GetInviteeFriendRsp (SUCC)
    255: (256, 2, None),  # GetTimeLimitAddUpDataRsp (NOT_OPEN)
    340: (341, 0, None),  # GetMpDataRsp (SUCC)
    346: (347, 2, None),  # MpGetTeamRsp (NOT_IN_TEAM)
    401: (402, 0, None),  # GetArmadaDataRsp (SUCC, status=0 not in armada)
    439: (440, 0, None),  # GetConsignedOrderDataRsp (SUCC empty avoids NOT_IN_ARMADA toast)
    467: (468, 2, None),  # GetArmadaStageRsp (NOT_IN_ARMADA)
    564: (565, 0, None),  # GetPediaRsp (SUCC)
    566: (567, 0, None),  # MpGetMatchInfoRsp (SUCC, empty match list avoids NO_MATCH_ROOM timeout popup)
    874: (875, 0, None),  # GetExtractReforgeActivityRsp (SUCC)
    878: (879, 2, None),  # GetOnlineRewardActivityRsp (ACTIVITY_NOT_OPEN)
    950: (951, 0, None),  # ArmadaMatrixGetScheduleRsp (SUCC)
    1153: (1154, 0, None),  # GeneralActivityGetScheduleRsp (SUCC)
    1361: (1362, 0, None),  # GetArmadaWarSeasonRsp (SUCC)
    1606: (1607, 0, None),  # GetDungeonsDataRsp (SUCC)
    1662: (1663, 0, None),  # GetReclaimActivityDataRsp (SUCC empty avoids NOT_OPEN toast)
    1686: (1687, 0, None),  # GetPhotoDataRsp (SUCC)
    1820: (1821, 0, None),  # GetMatrixRsp (SUCC)
    1890: (1891, 2, None),  # GetFarmActivityDataRsp (NOT_IN_SCHEDULE)
    1935: (1936, 2, None),  # GetTowerRaidActivityRsp (NOT_OPEN; rc=0 with activity_id=0 causes TowerChallengeData.RefreshData NRE)
    1985: (1986, 0, None),  # GetCurrencyExchangeInfoRsp (SUCC)
    2000: (2001, 0, None),  # GetCampaignRsp (SUCC)
    # Remaining Bridge/Dorm-return read-only queries verified against JP 2.9 global-metadata.dat
    88: (89, 0, None),      # EnterWorldChatroomRsp (SUCC)
    549: (550, 0, 3),       # GetMedalDataRsp (SUCC, _is_all=1)
    576: (577, 0, None),    # GetBuffEffectRsp (SUCC)
    642: (643, 0, None),    # GetMinuteStageRsp (SUCC)
    644: (645, 0, None),    # GetMinuteTimesRsp (SUCC)
    668: (669, 0, None),    # GetMasterPupilDataRsp (SUCC)
    690: (691, 0, 3),       # GetFrameDataRsp (SUCC, _is_all=1)
    694: (695, 0, None),    # GetSealedModeScheduleRsp (SUCC)
    753: (754, 0, None),    # GetMasterPupilApplyRsp (SUCC)
    766: (767, 0, None),    # GetWorldBossDataRsp (SUCC)
    820: (821, 0, None),    # SealedModeGetPlayerStatusRsp (SUCC)
    917: (918, 0, None),    # GetVersionActivityRsp (SUCC)
    1117: (1118, 0, None),  # GetHaveTakenShareRewardRsp (SUCC)
    1601: (1602, 0, None),  # GetSurveyDataRsp (SUCC)
    1688: (1689, 0, None),  # GetWikiDataRsp (SUCC)
    1692: (1693, 0, 2),     # GetPhonePendantDataRsp (SUCC, _is_all=1)
    1702: (1703, 0, None),  # GetAuthkeyRsp (SUCC)
    1750: (1751, 0, 3),     # GetEmojiDataRsp (SUCC, _is_all=1)
    1780: (1781, 0, None),  # GetRecommendGoodsRsp (SUCC)
    1800: (1801, 0, None),  # GetRpgTaleRsp (SUCC)
    # Peripheral offline-safe Armada / Social / MasterPupil / Cosmetics / Chat / OpenWorld / MP compat
    # Armada (舰团: 建团/搜索/申请/管理/矩阵/保卫战/委托/探索)
    403: (404, 1, None),    # CreateArmadaRsp (offline FAIL, avoids null armada NRE)
    405: (406, 0, None),    # SearchArmadaRsp (SUCC empty list)
    407: (408, 1, None),    # ApplyJoinArmadaRsp (FAIL)
    409: (410, 1, None),    # DealArmadaApplyRsp (FAIL)
    411: (412, 1, None),    # GetArmadaManageDataRsp (NOT_IN_ARMADA/FAIL)
    413: (414, 1, None),    # SetArmadaApplyRsp (FAIL)
    415: (416, 1, None),    # SetArmadaBulletinRsp (FAIL)
    417: (418, 0, None),    # GetRecommendArmadaRsp (SUCC empty list)
    419: (420, 1, None),    # TransferArmadaLeaderRsp (FAIL)
    421: (422, 1, None),    # SetArmadaPositionRsp (FAIL)
    423: (424, 1, None),    # KickArmadaMemberRsp (FAIL)
    425: (426, 1, None),    # DissolveArmadaRsp (FAIL)
    427: (428, 1, None),    # QuitArmadaRsp (FAIL)
    429: (430, 1, None),    # CancelApplyArmadaRsp (FAIL)
    431: (432, 1, None),    # LevelUpArmadaCabinRsp (FAIL)
    433: (434, 1, None),    # CancelLevelUpArmadaCabinRsp (FAIL)
    435: (436, 1, None),    # MoveArmadaCabinRsp (FAIL)
    441: (442, 1, None),    # ChooseConsignedOrderRsp (FAIL)
    443: (444, 1, None),    # FinishConsignedOrderRsp (FAIL)
    445: (446, 1, None),    # ResetConsignedOrderRsp (FAIL)
    457: (458, 1, None),    # EnterArmadaChatroomRsp (FAIL)
    463: (464, 0, None),    # GetArmadaDiscoveryRsp (SUCC empty)
    465: (466, 0, None),    # GetArmadaMemberDiscoveryListRsp (SUCC empty)
    469: (470, 1, None),    # ArmadaStageBeginRsp (FAIL)
    471: (472, 1, None),    # ArmadaStageEndRsp (FAIL)
    473: (474, 0, None),    # GetArmadaStageRewardRsp (SUCC empty)
    475: (476, 1, None),    # TakeArmadaStageRewardRsp (FAIL)
    483: (484, 1, None),    # CancelDissolveArmadaRsp (FAIL)
    485: (486, 0, None),    # GetArmadaBuildOwnershipRsp (SUCC empty)
    487: (488, 1, None),    # ReleaseArmadaBuildOwnershipRsp (FAIL)
    489: (490, 1, None),    # ArmadaSendMailRsp (FAIL)
    617: (618, 0, None),    # GetNewConsignedOrderDataRsp (SUCC empty)
    619: (620, 0, None),    # GetConsignedRewardRsp (SUCC empty)
    621: (622, 1, None),    # ChooseConsignedRewardRsp (FAIL)
    623: (624, 1, None),    # TakeConsignedRewardRsp (FAIL)
    625: (626, 0, None),    # GetConsignedRewardLogRsp (SUCC empty)
    647: (648, 1, None),    # OpenArmadaStageRsp (FAIL)
    654: (655, 0, None),    # ArmadaBossGetMpStatusRsp (SUCC empty)
    921: (922, 1, None),    # TakeArmadaAchievementRsp (FAIL)
    923: (924, 0, None),    # GetRecommendArmadaMemberListRsp (SUCC empty)
    952: (953, 1, None),    # ArmadaMatrixGetMainInfoRsp (FAIL)
    954: (955, 1, None),    # ArmadaMatrixAdvanceRsp (FAIL)
    956: (957, 1, None),    # ArmadaMatrixStageBeginRsp (FAIL)
    958: (959, 1, None),    # ArmadaMatrixStageEndRsp (FAIL)
    962: (963, 1, None),    # ArmadaMatrixSetAvatarTeamRsp (FAIL)
    964: (965, 0, None),    # ArmadaMatrixGetAvatarTeamRsp (SUCC empty)
    967: (968, 1, None),    # ArmadaMatrixSetCurAvatarTeamRsp (FAIL)
    969: (970, 1, None),    # ArmadaMatrixActivateBuffRsp (FAIL)
    971: (972, 0, None),    # ArmadaMatrixGetGenericItemRsp (SUCC empty)
    974: (975, 1, None),    # ArmadaMatrixExchangeExplorePowerRsp (FAIL)
    976: (977, 0, None),    # ArmadaMatrixGetExchangeExplorePowerInfoRsp (SUCC empty)
    978: (979, 1, None),    # ArmadaMatrixUseItemRsp (FAIL)
    984: (985, 1, None),    # ArmadaMatrixShopBuyRsp (FAIL)
    988: (989, 1, None),    # ArmadaMatrixChangeLevelRsp (FAIL)
    990: (991, 0, None),    # ArmadaMatrixGetLevelBriefDataRsp (SUCC empty)
    994: (995, 0, None),    # ArmadaMatrixGetScoreRewardInfoRsp (SUCC empty)
    996: (997, 0, None),    # ArmadaMatrixGetRankListRsp (SUCC empty)
    998: (999, 0, None),    # ArmadaMatrixGetOverviewRsp (SUCC empty)
    1000: (1001, 0, None),  # ArmadaMatrixGetLockedGridInfoRsp (SUCC empty)
    1002: (1003, 0, None),  # ArmadaMatrixGetTemporaryDepositRsp (SUCC empty)
    1004: (1005, 1, None),  # ArmadaMatrixChooseTemporaryDepositRsp (FAIL)
    1230: (1231, 1, None),  # QuickApplyJoinArmadaRsp (FAIL)
    1303: (1304, 1, None),  # ChangeArmadaNameRsp (FAIL)
    1305: (1306, 1, None),  # JoinArmadaElectionRsp (FAIL)
    1350: (1351, 1, None),  # ApplyArmadaWarRsp (FAIL)
    1352: (1353, 1, None),  # AutoApplyArmadaWarRsp (FAIL)
    1354: (1355, 1, None),  # GetArmadaWarDataRsp (FAIL)
    1356: (1357, 1, None),  # ArmadaWarStageBeginRsp (FAIL)
    1358: (1359, 1, None),  # ArmadaWarStageEndRsp (FAIL)
    1363: (1364, 0, None),  # GetArmadaWarPlayerRewardRsp (SUCC empty)
    1366: (1367, 0, None),  # GetArmadaWarContributionRankRsp (SUCC empty)
    1368: (1369, 0, None),  # GetArmadaWarArmadaRankRsp (SUCC empty)
    1370: (1371, 0, None),  # GetArmadaWarStrongholdRankRsp (SUCC empty)
    1372: (1373, 0, None),  # GetArmadaWarTeamDataRsp (SUCC empty)
    1376: (1377, 1, None),  # ArmadaWarCommandRsp (FAIL)
    1379: (1380, 0, None),  # GetArmadaWarHistoryRsp (SUCC empty)
    1382: (1383, 0, None),  # GetArmadaWarMessageRsp (SUCC empty)
    1401: (1402, 1, None),  # ArmadaMatrixUseTempBuffRsp (FAIL)
    1403: (1404, 1, None),  # ArmadaMatrixTakeFatigueRewardRsp (FAIL)
    1407: (1408, 1, None),  # ArmadaMatrixDialogChooseEventRsp (FAIL)
    # Friend / PlayerCard / MasterPupil / Newbie / Cosmetics
    66: (67, 1, None),      # AddFriendRsp (FAIL)
    68: (69, 1, None),      # DelFriendRsp (FAIL)
    227: (228, 1, None),    # AcceptFriendInviteRsp (FAIL)
    261: (262, 1, None),    # GetFriendIslandRsp (FAIL)
    263: (264, 1, None),    # HelpFriendIslandRsp (FAIL)
    265: (266, 1, None),    # LikeFriendIslandRsp (FAIL)
    551: (552, 0, None),    # MedalOpRsp (SUCC)
    586: (593, 1, None),    # SendPlayerCardMsgRsp (FAIL)
    666: (667, 1, None),    # AsMasterPupilCardRsp (FAIL)
    672: (673, 1, None),    # DealMasterPupilRsp (FAIL)
    674: (675, 1, None),    # MasterPupilEvalRsp (FAIL)
    687: (688, 0, None),    # GetMasterPupilCardRsp (SUCC empty)
    692: (693, 0, None),    # SetFrameUseRsp (SUCC)
    755: (756, 0, None),    # GetRecommendMasterPupilRsp (SUCC empty)
    757: (758, 0, None),    # GetMasterPupilMainDataRsp (SUCC empty)
    1694: (1695, 0, None),  # PhonePendantOpRsp (SUCC)
    # Chat / Chatworld / Chatgroup
    1645: (1646, 0, None),  # ChatReportRsp (SUCC)
    1654: (1655, 0, None),  # GetChatReportInfoRsp (SUCC empty)
    1658: (1659, 1, None),  # SendChatRedEnvelopeRsp (FAIL)
    1660: (1661, 1, None),  # TakeChatRedEnvelopeRsp (FAIL)
    1756: (1757, 1, None),  # EnterCommonChatworldRsp (FAIL)
    1758: (1759, 0, None),  # LeaveCommonChatworldRsp (SUCC)
    1763: (1764, 1, None),  # ChatworldUseItemRsp (FAIL)
    1765: (1766, 1, None),  # ChatworldChangeAvatarRsp (FAIL)
    1767: (1768, 0, None),  # GetChatworldListRsp (SUCC empty)
    1769: (1770, 1, None),  # ChatworldInteractRsp (FAIL)
    1965: (1966, 0, None),  # GetChatworldTreasureDataRsp (SUCC empty)
    1967: (1968, 1, None),  # OpenChatworldTreasureRsp (FAIL)
    2200: (2201, 1, None),  # CreateChatgroupRsp (FAIL)
    2202: (2203, 1, None),  # InviteChatgroupRsp (FAIL)
    2204: (2205, 0, None),  # GetChatgroupListRsp (SUCC empty)
    2206: (2207, 1, None),  # SetChatgroupRsp (FAIL)
    2208: (2209, 1, None),  # LeaveChatgroupRsp (FAIL)
    2212: (2213, 1, None),  # KickChatgroupMemberRsp (FAIL)
    2214: (2215, 1, None),  # DealChatgroupInviteRsp (FAIL)
    # OpenWorld & Multiplayer Lobby/Team offline-safe compat
    301: (302, 1, None),    # CreateLobbyRsp (FAIL)
    303: (304, 1, None),    # EnterLobbyRsp (FAIL)
    307: (308, 1, None),    # ExchangeLobbyAvatarRsp (FAIL)
    311: (312, 1, None),    # LobbyStageBeginRsp (FAIL)
    313: (314, 1, None),    # LobbyStageEndRsp (FAIL)
    317: (318, 1, None),    # KickLobbyMemberRsp (FAIL)
    319: (320, 1, None),    # SetLobbyFastEntranceRsp (FAIL)
    342: (343, 1, None),    # MpUpgradeSkillRsp (FAIL)
    344: (345, 1, None),    # MpResetSkillPointRsp (FAIL)
    348: (349, 1, None),    # MpCreateTeamRsp (FAIL)
    350: (351, 1, None),    # MpEnterTeamRsp (FAIL)
    354: (355, 1, None),    # MpKickFromTeamRsp (FAIL)
    356: (357, 1, None),    # MpTeamEnterLobbyRsp (FAIL)
    360: (361, 1, None),    # MpRaidResetCycleRsp (FAIL)
    362: (363, 1, None),    # MpTeamChangeLeaderRsp (FAIL)
    373: (374, 1, None),    # MpTeamLeaveLobbyRsp (FAIL)
    375: (376, 0, None),    # MpMemberSetClientStatusRsp (SUCC)
    381: (382, 0, None),    # MpReportPlayerRsp (SUCC)
    392: (393, 0, None),    # MpLikePlayerRsp (SUCC)
    396: (397, 0, None),    # MpTeamMemberSetVoiceIdRsp (SUCC)
    568: (569, 0, None),    # MpCancelMatchRsp (SUCC)
    570: (571, 0, None),    # MpGetLobbyRecommendRsp (SUCC empty)
    649: (650, 0, None),    # GetMpRaidRankRsp (SUCC empty)
    651: (652, 1, None),    # GetMpRaidSpecialRewardRsp (FAIL)
}
CONFIG_TAGS = {
    "stamina_recover_config_time": 2, "skill_point_recover_config_time": 3,
    "avatar_revive_hcoin_cost": 4, "same_type_power_up_rate": 5, "day_time_offset": 6,
    "power_up_scoin_cost_rate": 8, "max_friend_num": 9, "endless_min_player_level": 10,
}


# JP GetConfigRsp 16..30. Offline coefficients shared by 1.9 and 3.0.
COMBAT_WEIGHTS = (
    100, 2000, 300, 1000,  # base, star, level, unlock star
    300, 1,                # skills, island
    100, 5000, 1000, 200,  # weapon
    60, 5000, 1000, 200, 500,  # stigmata including set bonus
)


def config(save, codec, note_open, catalog):
    state = save.reload()
    values = state.get("local_config", {}).get("values", {})
    if not CONFIG_TAGS.keys() <= values.keys():
        note_open("local policy config missing")
        return None
    values = {**values, **resource_recovery.recovery_intervals(state)}
    # Older saves use the verified SEA 2.4 bridge policy for the coin cap.
    coin_limit = values.get("scoin_limit", 100_000_000)
    # Match B24's offline ceiling so a native Lv4 head tap can award 3000.
    max_goodfeel = values.get("avatar_max_add_goodfeel", 99_999_999)
    # Local policy checks the stage this server can settle. The JP constructor
    # initializes both lists, so only the checked stage ID needs to be sent.
    stage_check_config = codec.field(1, settlement_stage(catalog)["levelId"])
    return 111, (
        codec.field(1, 0) + codec.encode_record(values, CONFIG_TAGS)
        + codec.field(7, int(time.time())) + codec.field(12, max_goodfeel)
        + b"".join(codec.field(tag, value) for tag, value in enumerate(COMBAT_WEIGHTS, 16))
        + codec.field(41, coin_limit)
        + codec.field(56, 20) + codec.field(59, 10)
        + codec.field(85, stage_check_config)
        + codec.field(87, 1)
    ), 0


def player_card(save, request, codec, note_open):
    from modules29.social import visible_card_slots
    state = save.reload()
    card = state.get("player_card") or {}
    avatars, badges = visible_card_slots(state)
    payload = bytearray(codec.field(1, 0))
    if 1 in request:
        if len(request[1]) != 1 or type(request[1][0]) is not int:
            return 581, codec.field(1, 1), 1
        payload.extend(codec.field(2, request[1][0]))
    payload.extend(b"".join(codec.field(3, avatar_id) for avatar_id in avatars))
    payload.extend(b"".join(codec.field(4, medal_id) for medal_id in badges))
    if "msg_config" in card:
        payload.extend(codec.field(5, card["msg_config"]))
    payload.extend(codec.field(6, b""))  # JP initializes msg_list when this object is present.
    return 581, bytes(payload), 0


def settings(save, request, codec, note_open):
    state = save.reload()
    cfg = state.get("client_settings") or {}
    kind = request.get(1, [1])[0]
    if type(kind) is not int or kind not in (0,1,2,3,4):
        return 1777, codec.field(1,2), 2
    payload = codec.field(1,1)
    if 1 in request:
        payload += codec.field(2,kind)
    if kind in (0,1,2):
        payload += codec.field(3,int(cfg.get("weekly_guide_switch_on",False)))
    # Tag 4 is a repeated message. The legacy integer placeholders do not
    # describe an SNS setting and must never be serialized as scalar tags.
    if kind in (0, 1, 3):
        from modules29.social import display_access_wire
        payload += display_access_wire(state, 4, codec)
    if kind in (0,1,4):
        for a in state.get("avatars", ()):
            art = a.get("artifact")
            if a.get("star") and art and art.get("level"):
                value = codec.field(1,a["id"]) + codec.field(2,int(art.get("switch_on",True)))
                payload += codec.field(5,value)
    return 1777, payload, 1


def preview_settings(save, request, codec, note_open):
    """1778 follows 591 even when the user is looking at their own card."""
    from modules29 import friends, social
    fail = 1779, codec.field(1, 2), 2
    if set(request) != {1, 2} or any(len(v) != 1 or type(v[0]) is not int for v in request.values()):
        return fail
    target, kind = request[1][0], request[2][0]
    state = save.reload()
    own = target == state['uid']
    if kind not in (1, 2, 3) or (not own and target not in friends.assistant_uids()):
        return fail
    settings = state if own else {}
    payload = codec.field(1, 1) + codec.field(2, target) + codec.field(3, kind)
    if kind in (1, 2):
        payload += codec.field(4, int(settings.get('client_settings', {}).get('weekly_guide_switch_on', False)))
    if kind in (1, 3):
        payload += social.display_access_wire(settings, 5, codec, defaults=True)
    return 1779, payload, 1


def profile_mentors(save, request, codec, note_open):
    """An offline profile has no master-pupil links. Do not invent a mentor."""
    from modules29 import friends
    try:
        ids = codec.numeric_list(request, 1)
    except ValueError:
        return 765, codec.field(1, 1), 1
    if set(request) != {1} or not ids or len(set(ids)) != len(ids):
        return 765, codec.field(1, 1), 1
    known = friends.assistant_uids() | {save.reload()['uid']}
    if not set(ids) <= known:
        return 765, codec.field(1, 8), 8
    # PlayerCreditDialogV2 indexes both lists in parallel. An empty entry
    # represents NONE, whereas a missing row raises ArgumentOutOfRange.
    payload = codec.field(1, 0) + b"".join(codec.field(2, uid) for uid in ids)
    return 765, payload + codec.field(3, b"") * len(ids), 0


def client_report(save, request, codec, note_open):
    report = {}
    for tag, name in ((1, "report_type"), (2, "report_value")):
        if tag in request:
            if len(request[tag]) != 1 or not isinstance(request[tag][0], bytes):
                raise ValueError("invalid report")
            report[name] = request[tag][0].decode("utf-8")
    save.append_report(report)
    return 1227, codec.field(1, 0), 0


def mission_progress(save, request, codec, note_open):
    if request.get(1) == [260]:
        # JP MISSION_OPENWORLD_HACK_ITEM. Activity and returnee schedules are
        # unavailable; keep progress independent of any reward entitlement.
        if (set(request)-{1,2,3,4,5} or request.get(2,[0]) != [0]
                or request.get(4) != [1] or len(request.get(3,())) != 1
                or request[3][0] not in (b'0',b'1',b'2',b'3',b'4',b'5',b'6',b'7',b'8')
                or request.get(5) not in ([900405],[900406],[900407])):
            return 118, codec.field(1,1), 1
        with save.lock:
            state = save.reload()
            ow = state.get('openworld', {})
            if ow.get('active_map_id') != 2:
                return 118, codec.field(1,2), 2
            counts = ow.setdefault('hack_counts', {})
            key = request[3][0].decode('ascii')
            counts[key] = min(0xffffffff, counts.get(key,0)+1)
            save.commit()
        return 118, codec.field(1,0), 0
    # 276 = MISSION_WIKI_CG_NUM. The client resends its total at login.
    if request.get(1) != [276]:
        note_open("unsupported mission finish way")
        return 118, codec.field(1, 2), 2
    count = request.get(4, [])
    if (set(request) - {1, 2, 3, 4, 5} or request.get(2, [0]) != [0]
            or request.get(3, [b""]) != [b""] or request.get(5, [0]) != [0]
            or len(count) != 1 or type(count[0]) is not int or not 0 <= count[0] <= 0xffffffff):
        return 118, codec.field(1, 1), 1
    with save.lock:
        state = save.reload()
        if state.get('wiki_cg_count') != count[0]:
            state['wiki_cg_count'] = count[0]
            save.commit()
    return 118, codec.field(1, 0), 0


def warehouse(save, request, codec, note_open):
    # Same offline membership as 401/467. 448 has a distinct NOT_IN_ARMADA code.
    rc = 1 if request else 2
    return 448, codec.field(1, rc), rc


def finish_guide(save, request, codec, note_open):
    ids = codec.numeric_list(request, 1)
    committed = save.finish_local_cg(ids, request.get(2, [0]) == [1])
    if committed is None:
        note_open("unsupported guide; no mutation")
        return 130, codec.field(1, 1), 1
    payload = codec.field(1, 0) + b"".join(codec.field(2, guide_id) for guide_id in committed)
    return 130, payload + codec.field(3, 1), 0


HANDLERS = {580: player_card, 764: profile_mentors, 1775: settings, 1778: preview_settings,
            1226: client_report,
            117: mission_progress, 447: warehouse, 129: finish_guide}
COMMANDS = (
    HANDLERS.keys() | EMPTY_SNAPSHOTS.keys() | BRIDGE_COMPAT_RESPONSES.keys()
    | entry_snapshots._ENTRY_COMMANDS.keys() | {110, 233, 602, 627, 1771}
)


def medal_data(save, codec):
    from modules29.social import medals as owned_medals
    with save.lock:
        medals = owned_medals(save.reload())
    rows = b''.join(codec.field(2, codec.field(1, mid) + codec.field(2, expiry))
                    for mid, expiry in sorted(medals.items()))
    return 550, codec.field(1, 0) + rows + codec.field(3, 1), 0


def dispatch(cmd, save, body, codec, note_open, catalog):
    if cmd == 1771:
        from modules29 import friends
        return friends.show_profile(save, body, codec, catalog)
    if cmd == 549:
        return medal_data(save, codec)
    if cmd == 1502:
        # Silently drop GetLobbyStatReq: returning 1503 GetLobbyStatRsp triggers
        # MonoMPPanel.OnPacket NullReferenceException on WorldMapFeatureContentSelectPageContext.
        return None
    if cmd in BRIDGE_COMPAT_RESPONSES:
        rsp_cmd, rc, flag = BRIDGE_COMPAT_RESPONSES[cmd]
        payload = codec.field(1, rc)
        if flag:
            payload += codec.field(flag, 1)
        return rsp_cmd, payload, rc
    request = codec.decode(body)
    if cmd == 110:
        return config(save, codec, note_open, catalog)
    if cmd in HANDLERS:
        return HANDLERS[cmd](save, request, codec, note_open)
    if cmd in entry_snapshots._ENTRY_COMMANDS:
        return entry_snapshots.gameplay_entry(cmd, save, request, codec, note_open)
    if cmd == 233:
        ids = request.get(1, [])
        if set(request) != {1} or len(ids) != 1 or not isinstance(ids[0], int):
            return 234, codec.field(1, 1), 1
        if ids[0] not in entry_snapshots._CHAPTERS:
            return 234, codec.field(1, 2), 2
        state = save.reload()
        rows = state.get('local_snapshots', {}).get('extra_story_chapters')
        try:
            if rows is None or rows == [] or extra_story.live_chapters(state):
                rows = local_modes.story(state)
            return 234, entry_snapshots.extra_story_activity(rows, ids[0], codec), 0
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            note_open('story activity unavailable: ' + str(exc))
            return 234, codec.field(1, 1), 1
    if cmd == 627:
        saved = save.reload()
        snapshots = saved.get('local_snapshots', {})
        if 'ex_boss_info' in snapshots and 'exboss_runtime' not in saved:
            note_open('rank snapshot missing for existing boss progress')
            return 628, codec.field(1, 1), 1
        from modules29 import exboss
        return exboss.rank(save, body, codec, catalog)
    if cmd == 602:
        ids = request.get(1, [])
        if set(request) - {1} or len(ids) != 1 or not isinstance(ids[0], int):
            note_open('challenge chapter request missing or invalid')
            return 603, codec.field(1, 1), 1
        state = save.reload()
        key = str(ids[0])
        runtime = state.get('extra_story_challenge_runtime', {})
        modes = state.get('local_snapshots', {}).get('extra_story_challenge_modes', {})
        row = None
        try:
            live_payload = extra_story.encode_challenge_mode_rsp(state, ids[0], codec)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            note_open('challenge projection unavailable: ' + str(exc))
            return 603, codec.field(1, 1) + codec.field(5, ids[0]), 1
        if live_payload is not None:
            return 603, live_payload, 0
        if isinstance(runtime, dict) and key in runtime:
            note_open('invalid challenge mode')
            return 603, codec.field(1, 1) + codec.field(5, ids[0]), 1
        if isinstance(modes, dict) and key in modes:
            row = modes[key]
        else:
            try:
                row = local_modes.challenge_initial(state, ids[0])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                note_open('challenge projection unavailable: ' + str(exc))
        if not isinstance(row, dict):
            note_open('challenge chapter snapshot missing')
            return 603, codec.field(1, 1) + codec.field(5, ids[0]), 1
        try:
            payload = entry_snapshots._wire_message('GetExtraStoryChallengeModeDataRsp',
                        {'retcode': 0, **row, 'chapter_id': ids[0]}, codec)
        except (KeyError, TypeError, ValueError) as exc:
            note_open(str(exc))
            return 603, codec.field(1, 1) + codec.field(5, ids[0]), 1
        return 603, payload, 0
    key, response, flag = EMPTY_SNAPSHOTS[cmd]
    state = save.reload()
    snapshot = state.get("local_snapshots", {})
    if cmd in (125, 231):
        rows = snapshot.get(key)
        live = ('weekday_training' in state or state.get('gm_weekday_all_open')) if cmd == 125 else (
            extra_story.live_chapters(state))
        projected = rows is None or rows == [] or live
        if projected:
            try:
                rows = local_modes.weekday(state) if cmd == 125 else local_modes.story(state)
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                note_open('offline projection unavailable: ' + str(exc))
                return None
        if not isinstance(rows, list):
            note_open("snapshot missing or invalid")
            return None
        try:
            if cmd == 125:
                payload = entry_snapshots.weekday(rows, codec)
            else:
                keys = None if live else snapshot.get('extra_story_chapter_keys')
                if keys is None:
                    keys = local_modes.story_keys(rows) if projected else []
                if not isinstance(keys, list):
                    raise ValueError('invalid story chapter keys')
                payload = entry_snapshots.extra_story(rows, codec, keys) + extra_story.extra_data_suffix(state, codec)
        except (ValueError, TypeError) as exc:
            note_open(str(exc))
            return None
        return response, payload, 0
    if key not in snapshot or snapshot[key]:
        note_open("snapshot missing or nonempty encoder unavailable")
        return None
    payload = codec.field(1, 0)
    if flag:
        payload += codec.field(flag, 1)
    return response, payload, 0
