"""Unit tests for R21: Memory Arena (ExBoss) full loop + peripheral/Armada compat."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

SERVER29 = Path(__file__).resolve().parents[1]
if str(SERVER29) not in sys.path:
    sys.path.insert(0, str(SERVER29))

from game29 import CODEC as c, Context
from modules29 import exboss, init_compat, router, social
from save29 import Save

FIXTURES = SERVER29 / 'fixtures'


def _make_ctx(td: Path) -> Context:
    save_path = td / 'save.json'
    state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
    state.setdefault('local_snapshots', {}).pop('ex_boss_schedule', None)
    state.setdefault('local_snapshots', {}).pop('ex_boss_info', None)
    # Ensure at least 2 distinct owned avatars with distinct weapons for lock tests
    owned = [a for a in state['avatars'] if a.get('star', 0)]
    if len(owned) < 2:
        state['avatars'].append({
            'id': 102, 'star': 3, 'level': 80, 'exp': 0, 'fragment': 0,
            'weapon_unique_id': 0, 'stigmata_unique_id_1': 0,
            'stigmata_unique_id_2': 0, 'stigmata_unique_id_3': 0,
        })
    save_path.write_text(json.dumps(state), encoding='utf8')
    return Context(td / 'out', save_path)


class ExBossClosedLoopTests(unittest.TestCase):
    def test_schedule_info_begin_end_lock_reward_rank_and_idempotence(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = _make_ctx(Path(td))
            note = lambda _: None

            # 1. Schedule (608->609) & Info (610->611)
            rsp_cmd, body, rc = init_compat.dispatch(608, ctx.save, b'', c, note, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (609, 0))
            sched = c.decode(body)
            self.assertEqual(sched[4], [38])

            rsp_cmd, body, rc = init_compat.dispatch(610, ctx.save, b'', c, note, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (611, 0))
            info = c.decode(c.decode(body)[2][0])
            self.assertEqual(info[1], [0])   # enter_times = 0
            self.assertEqual(info[3], [103]) # Lv 80 -> rank_id 103
            boss_entries = [c.decode(raw) for raw in info[4]]
            self.assertEqual(len(boss_entries), 3)
            boss0 = boss_entries[0][1][0]
            boss1 = boss_entries[1][1][0]
            meta0 = exboss.MONSTERS[boss0]

            owned = [a['id'] for a in ctx.save.reload()['avatars'] if a.get('star', 0)]
            a1, a2 = owned[0], owned[1]

            # 2. Begin (629->630) on boss0 with [a1], plus idempotent retry
            begin_req = c.field(1, a1) + c.field(2, boss0)
            self.assertEqual(router.dispatch(629, ctx.save, begin_req, c, ctx.catalog)[2], 0)
            self.assertEqual(router.dispatch(629, ctx.save, begin_req, c, ctx.catalog)[2], 0)
            # Mismatched active begin fails
            self.assertEqual(router.dispatch(629, ctx.save, c.field(1, a2) + c.field(2, boss1), c, ctx.catalog)[2], 1)

            # 3. End (631->632) win with score 5000 -> unlocks boss0 next tier, locks a1, grants score rewards
            end_req = c.field(1, 1) + c.field(4, boss0) + c.field(5, 5000)
            rsp_cmd, end_body, rc = router.dispatch(631, ctx.save, end_req, c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (632, 0))
            dec_end = c.decode(end_body)
            self.assertEqual((dec_end[2], dec_end[3]), ([1], [boss0]))

            # Idempotent retry of identical 631 succeeds without double-granting
            self.assertEqual(router.dispatch(631, ctx.save, end_req, c, ctx.catalog), (632, end_body, 0))

            # Pop 633 score reward notify (Lv80 config 103 has thresholds 2000 & 4000 <= 5000)
            notify = exboss.pop_score_reward_notify(ctx.save, c)
            self.assertIsNotNone(notify)
            self.assertEqual(notify[0], 633)
            self.assertGreaterEqual(len(c.decode(notify[1])[1]), 2)
            self.assertIsNone(exboss.pop_score_reward_notify(ctx.save, c))

            # 4. Info reflects enter_times=1, score=5000, locked avatar a1, advanced boss_id
            _, body2, rc2 = init_compat.dispatch(610, ctx.save, b'', c, note, ctx.catalog)
            self.assertEqual(rc2, 0)
            info2 = c.decode(c.decode(body2)[2][0])
            self.assertEqual(info2[1], [1])
            b0_after = c.decode(info2[4][0])
            expected_next = meta0['BossNextId'] if meta0['BossNextId'] in exboss.MONSTERS else boss0
            self.assertEqual(b0_after[1], [expected_next])
            self.assertEqual(b0_after[3], [a1])
            self.assertEqual(b0_after[6], [5000])

            # 5. Cross-boss lock: using locked avatar a1 on boss1 must fail; a2 succeeds
            self.assertEqual(router.dispatch(629, ctx.save, c.field(1, a1) + c.field(2, boss1), c, ctx.catalog)[2], 1)
            self.assertEqual(router.dispatch(629, ctx.save, c.field(1, a2) + c.field(2, boss1), c, ctx.catalog)[2], 0)
            # Quit (status=3) clears active without locking a2 or advancing boss1
            self.assertEqual(router.dispatch(631, ctx.save, c.field(1, 3) + c.field(4, boss1) + c.field(5, 0), c, ctx.catalog)[2], 0)

            # 6. Rank (627->628) returns 1.9-aligned leaderboard with top-3 locked to Abyss top leaders
            rsp_cmd, rbody, rc = init_compat.dispatch(627, ctx.save, c.field(1, 103), c, note, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (628, 0))
            rdata = c.decode(c.decode(rbody)[2][0])
            self.assertEqual(rdata[1], [1])  # my_rank_type = 1 (ranked)
            self.assertEqual(rdata[4], [5000])
            self.assertGreaterEqual(rdata[2][0], 4)  # Cannot beat locked top 3 in 高级区
            rank_list = [c.decode(raw) for raw in rdata[3]]
            self.assertEqual(len(rank_list), 20)
            top3_names = tuple(entry[4][0].decode('utf-8') for entry in rank_list[:3])
            from modules29 import endless
            self.assertEqual(top3_names, endless._INFINITE_LEADERS)

            # 7. GM describe & reset (1.9 cleanup preserves claimed_score_rewards & increments gm_reset_count)
            desc = exboss.gm_describe(ctx.save.reload())
            self.assertTrue(desc['available'])
            self.assertTrue(desc['entered'])
            self.assertEqual(desc['total_score'], 5000)
            state_live = deepcopy(ctx.save.reload())
            claimed_before = list(state_live['exboss_runtime'].get('claimed_score_rewards', []))
            exboss.gm_reset(state_live)
            self.assertEqual(exboss.gm_describe(state_live)['total_score'], 0)
            self.assertEqual(state_live['exboss_runtime']['claimed_score_rewards'], claimed_before)
            self.assertEqual(state_live['exboss_runtime']['gm_reset_count'], 1)


class PeripheralCompatTests(unittest.TestCase):
    def test_armada_and_peripheral_compat_return_clean_responses(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = _make_ctx(Path(td))
            note = lambda _: None
            # No overlap between init_compat.BRIDGE_COMPAT_RESPONSES and router.COMMANDS
            self.assertEqual(set(init_compat.BRIDGE_COMPAT_RESPONSES) & set(router.COMMANDS), set())
            # Key Armada, Friend, MasterPupil, Cosmetics, Chat, OpenWorld, MP commands
            expected_pairs = [
                (403, 404, 1),   # CreateArmadaReq -> FAIL (offline)
                (405, 406, 0),   # SearchArmadaReq -> SUCC empty
                (417, 418, 0),   # GetRecommendArmadaReq -> SUCC empty
                (407, 408, 1),   # ApplyJoinArmadaReq -> FAIL
                (463, 464, 0),   # GetArmadaDiscoveryReq -> SUCC empty
                (66, 67, 1),     # AddFriendReq -> FAIL
                (551, 552, 0),   # MedalOpReq -> SUCC
                (692, 693, 0),   # SetFrameUseReq -> SUCC
                (1694, 1695, 0), # PhonePendantOpReq -> SUCC
                (755, 756, 0),   # GetRecommendMasterPupilReq -> SUCC empty
                (2204, 2205, 0), # GetChatgroupListReq -> SUCC empty
                (301, 302, 1),   # CreateLobbyReq -> FAIL
            ]
            for cmd in (501, 1051, 1635):
                self.assertNotIn(cmd, init_compat.COMMANDS)
                rsp, wire, rc = router.dispatch(cmd, ctx.save, b'', c, ctx.catalog)
                self.assertEqual((rsp, rc), (cmd + 1, 0))
                self.assertGreater(len(c.decode(wire)), 1)
            for req_cmd, rsp_cmd, exp_rc in expected_pairs:
                got_cmd, payload, got_rc = init_compat.dispatch(req_cmd, ctx.save, b'', c, note, ctx.catalog)
                self.assertEqual((got_cmd, got_rc), (rsp_cmd, exp_rc), f'cmd {req_cmd}')
                self.assertEqual(c.decode(payload)[1], [exp_rc])

    def test_change_player_card_persists_owned_avatars(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = _make_ctx(Path(td))
            owned = [a['id'] for a in ctx.save.reload()['avatars'] if a.get('star', 0)]
            req = c.field(1, 1) + c.field(2, owned[0]) + c.field(2, owned[1]) + c.field(2, 0)
            rsp_cmd, body, rc = router.dispatch(582, ctx.save, req, c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (583, 0))
            self.assertEqual(ctx.save.reload()['player_card']['avatar_ids'], [owned[0], owned[1], 0])
            # Unowned avatar ID rejected
            bad = c.field(1, 1) + c.field(2, 999999)
            self.assertEqual(router.dispatch(582, ctx.save, bad, c, ctx.catalog)[2], 1)

    def test_preset_friends_and_assistant_stage_begin(self):
        with tempfile.TemporaryDirectory() as td:
            ctx = _make_ctx(Path(td))
            # 64 -> 65 GetFriendListRsp returns the 2 preset friends from 1.9
            rsp_cmd, body, rc = router.dispatch(64, ctx.save, b'', c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (65, 0))
            dec = c.decode(body)
            self.assertEqual(dec[3], [1])
            self.assertEqual(dec[4], [2])
            uids = [c.decode(raw)[1][0] for raw in dec[2]]
            self.assertEqual(uids, [21001, 21002])

            # 76 -> 77 GetRecommendFriendListRsp respects filter_uid_list
            rsp_cmd, rbody, rc = router.dispatch(76, ctx.save, c.field(2, 21001), c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (77, 0))
            rec_uids = [c.decode(raw)[1][0] for raw in c.decode(rbody)[2]]
            self.assertEqual(rec_uids, [21002])

            # 72 -> 73 GetPlayerDetailDataRsp returns detail for 21001, rejects unknown
            rsp_cmd, dbody, rc = router.dispatch(72, ctx.save, c.field(1, 21001), c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (73, 0))
            self.assertEqual(c.decode(c.decode(dbody)[2][0])[1], [21001])
            self.assertEqual(router.dispatch(72, ctx.save, c.field(1, 99999), c, ctx.catalog)[2], 1)

            # 590 -> 591 GetOtherPlayerCardDataRsp returns card_data + player_data for 21002
            rsp_cmd, cbody, rc = router.dispatch(590, ctx.save, c.field(1, 21002), c, ctx.catalog)
            self.assertEqual((rsp_cmd, rc), (591, 0))
            cdec = c.decode(cbody)
            self.assertEqual(cdec[2], [21002])
            self.assertIn(3, cdec)
            self.assertIn(4, cdec)

            # 43 -> 44 StageBeginReq accepts preset friend 21001 as assistant_uid (tag 3)
            owned = [a['id'] for a in ctx.save.reload()['avatars'] if a.get('star', 0)]
            stage_id = ctx.catalog['records']['StageData_Main'][0]['levelId']
            req = c.field(1, stage_id) + c.field(2, owned[0]) + c.field(3, 21001)
            self.assertEqual(router.dispatch(43, ctx.save, req, c, ctx.catalog)[2], 0)


if __name__ == '__main__':
    unittest.main()
