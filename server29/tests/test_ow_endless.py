"""End-to-end tests for Dirac Sea (OpenworldEndless, endless_type=2) & dual-mode Endless."""
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import game29
from modules29 import endless, entry_snapshots, ow_endless, router


class DummySave:
    def __init__(self, state):
        self.data = state
        self.lock = threading.RLock()

    def reload(self):
        return self.data

    def commit(self):
        pass


def _make_state(level=80):
    return {
        'uid': 10001,
        'main': {
            'nickname': 'Captain',
            'level': level,
            'hcoin': 1000,
            'scoin': 50000,
            'stamina': 160,
            'assistant_avatar_id': 101,
        },
        'avatars': [
            {'id': 101, 'star': 3, 'level': 80, 'weapon_unique_id': 1},
            {'id': 201, 'star': 3, 'level': 75, 'weapon_unique_id': 0},
            {'id': 301, 'star': 2, 'level': 70, 'weapon_unique_id': 0},
        ],
        'weapons': [{'unique_id': 1, 'id': 10001, 'level': 50}],
        'stigmata': [],
        'materials': [],
    }


class TestDiracSea(unittest.TestCase):
    def test_dual_mode_status_and_switch(self):
        save = DummySave(_make_state(80))
        cmd, payload, rc = endless.status(save, b'', game29, None)
        self.assertEqual((cmd, rc), (1265, 0))
        dec = game29.decode(payload)
        self.assertEqual(dec[1][0], 0)
        self.assertEqual(dec[3][0], 1)  # default Old Endless
        statuses = [game29.decode(raw) for raw in dec[2]]
        self.assertEqual([s[1][0] for s in statuses], [1, 2])
        self.assertEqual(statuses[1][9][0], 1)  # can_join_in

        # Switch to Dirac Sea (2)
        cmd, payload, rc = router.COMMANDS[1268](save, game29.field(1, 2), game29, None)
        self.assertEqual((cmd, rc), (1269, 0))
        _, payload2, _ = endless.status(save, b'', game29, None)
        self.assertEqual(game29.decode(payload2)[3][0], 2)

        # Invalid type rejected
        _, _, rc_bad = router.COMMANDS[1268](save, game29.field(1, 9), game29, None)
        self.assertEqual(rc_bad, 1)

    def test_first_floor_progress_round_trip(self):
        save = DummySave(_make_state(80))
        rt, _, _ = ow_endless._ensure_runtime(save.data)
        cleared = [104, 101, 105, 2303, 102, 121]
        rt.update(score=7500, max_score=7500, finish_monster_group_list=list(cleared))
        f, dec = game29.field, game29.decode
        def progress(body, key):
            return {dec(r)[1][0]:dec(r)[2][0] for r in dec(body)[key]}
        expected = dict.fromkeys(cleared, 10000)
        _, body, rc = ow_endless.data(save, b'', game29, None)
        self.assertEqual(rc, 0)
        self.assertEqual(progress(body, 26), expected)
        _, body, rc = ow_endless.finish_monster_group(save, f(1, 104), game29, None)
        self.assertEqual(dec(body)[5], [7500])
        self.assertEqual(progress(body, 10), expected)
        _, _, rc = ow_endless.set_monster_group_progress(save, f(1,106)+f(2,10000),game29,None)
        self.assertNotEqual(rc,0)
        _, body, rc = ow_endless.set_monster_group_progress(save, f(1,106)+f(2,9999),game29,None)
        self.assertEqual(progress(body, 2), {**expected,106:9999})
        self.assertEqual(save.data['ow_endless_runtime']['finish_monster_group_list'],cleared)

    def test_get_data_and_inner_stage(self):
        save = DummySave(_make_state(80))
        notes = []
        cmd, payload, rc = entry_snapshots.gameplay_entry(1251, save, {}, game29, notes.append)
        self.assertEqual((cmd, rc), (1252, 0))
        dec = game29.decode(payload)
        self.assertEqual(dec[1][0], 0)
        self.assertEqual(dec[3][0], 3)  # Master playerGroup
        self.assertIn(dec[4][0], (31, 32, 33, 34, 35))
        self.assertEqual(len(dec[8]), 20)  # self + 19 bots
        self.assertEqual(len(dec[9]), 20)
        self.assertGreater(dec[10][0], 0)  # random_seed
        self.assertIn(dec[13][0], ow_endless.BATTLE_CONFIGS_BY_ID)
        self.assertEqual(dec[17][0], 1)  # is_just_join first time
        self.assertEqual(dec[18][0], 35)  # cur_top_group_level
        self.assertGreater(dec[21][0], 0)  # invasion_id
        self.assertEqual(dec[22], [35])  # JP group 31, Lua scales by 0.001

        # Second call clears is_just_join
        _, payload2, _ = entry_snapshots.gameplay_entry(1251, save, {}, game29, notes.append)
        self.assertEqual(game29.decode(payload2)[17][0], 0)

        # Stage inner data for area 3011
        cmd, inner_payload, rc = router.COMMANDS[1258](save, game29.field(1, 3011), game29, None)
        self.assertEqual((cmd, rc), (1259, 0))
        idec = game29.decode(inner_payload)
        self.assertEqual(len(idec[2]), 8)

    def test_full_battle_scoring_buffs_and_base_rewards(self):
        save = DummySave(_make_state(80))
        ow_endless.data(save, b'', game29, None)
        rt = save.data['ow_endless_runtime']
        bc = ow_endless.BATTLE_CONFIGS_BY_ID[rt['battle_config_id']]
        sc = ow_endless.AREA_SCORE_CONFIGS[bc['areaScoreConfigID']]
        first_normal = sc['monsterFloors'][0][0]
        first_boss = sc['bossGroups'][0]

        # Change avatar lineup
        cmd, _, rc = router.COMMANDS[1282](
            save, game29.field(1, 101) + game29.field(1, 201), game29, None
        )
        self.assertEqual((cmd, rc), (1283, 0))
        _, _, rc_bad = router.COMMANDS[1282](save, game29.field(1, 9999), game29, None)
        self.assertEqual(rc_bad, 2)

        # Use buff item 150001
        cmd, upay, rc = router.COMMANDS[1254](
            save, game29.field(1, 150001) + game29.field(4, 1), game29, None
        )
        self.assertEqual((cmd, rc), (1255, 0))
        udec = game29.decode(upay)
        self.assertEqual(len(udec[5]), 1)  # active effect_item_list

        # BattleBegin -> SetProgress -> FinishMonsterGroup -> BattleEnd
        cmd, _, rc = router.COMMANDS[1270](
            save, game29.field(1, 1) + game29.field(3, first_normal) + game29.field(5, 'tx1'), game29, None
        )
        self.assertEqual((cmd, rc), (1271, 0))

        cmd, ppay, rc = router.COMMANDS[1280](
            save, game29.field(1, first_normal) + game29.field(2, 50), game29, None
        )
        self.assertEqual((cmd, rc), (1281, 0))
        self.assertEqual(len(game29.decode(ppay)[2]), 1)

        cmd, fpay, rc = router.COMMANDS[1256](
            save,
            game29.field(1, first_normal) + game29.field(4, 1) + game29.field(8, 'tx1'),
            game29,
            None,
        )
        self.assertEqual((cmd, rc), (1257, 0))
        fdec = game29.decode(fpay)
        expected_pts = ow_endless.MONSTER_GROUP_SCORES[first_normal]
        self.assertEqual(fdec[5][0], expected_pts)
        self.assertEqual(fdec[7][0], 0)  # old_score
        self.assertEqual(game29.decode(fdec[10][0]), {1:[first_normal], 2:[10000], 3:[50]})
        self.assertEqual(fdec[8][0], 0)  # not boss
        self.assertEqual(len(fdec[4]), 1)  # buff item cleared
        self.assertEqual(fdec[9][0].decode('utf8'), 'tx1')

        # Re-setting progress on finished group returns HAS_FINISHED (4)
        _, _, rc_fin = router.COMMANDS[1280](
            save, game29.field(1, first_normal) + game29.field(2, 60), game29, None
        )
        self.assertEqual(rc_fin, 4)
        self.assertEqual(router.COMMANDS[1272](
            save, game29.field(1, 1) + game29.field(6, 1) + game29.field(11, 'tx1'), game29, None)[2], 0)
        self.assertEqual(router.COMMANDS[1270](
            save, game29.field(1, 17) + game29.field(3, first_boss), game29, None)[2], 0)

        # Finish boss with extra_score > cap (should cap at 1000)
        cmd, bpay, rc = router.COMMANDS[1256](
            save,
            game29.field(1, first_boss) + game29.field(3, 2500) + game29.field(4, 17),
            game29,
            None,
        )
        self.assertEqual((cmd, rc), (1257, 0))
        bdec = game29.decode(bpay)
        boss_pts = ow_endless.MONSTER_GROUP_SCORES[first_boss]
        self.assertEqual(bdec[8][0], 1)  # is_boss
        self.assertEqual(bdec[5][0], expected_pts + boss_pts + 1000)

        cmd, _, rc = router.COMMANDS[1272](save, game29.field(1, 17) + game29.field(6, 1), game29, None)
        self.assertEqual((cmd, rc), (1273, 0))

        # Claim base rewards for type=2 (Dirac Sea)
        hcoin_before = save.data['main']['hcoin']
        cmd, rpay, rc = router.COMMANDS[1201](save, game29.field(1, 2), game29, None)
        self.assertEqual((cmd, rc), (1202, 0))
        rdec = game29.decode(rpay)
        self.assertEqual(rdec[5][0], 2)  # ENDLESS_TYPE_OPENWORLD
        self.assertGreater(rdec[2][0], 0)  # reward_progress
        self.assertGreaterEqual(save.data['main']['hcoin'], hcoin_before)

    def test_report_trap_invasion_top_group_and_gm(self):
        save = DummySave(_make_state(80))
        ow_endless.data(save, b'', game29, None)

        # Report scene gear & verify in stage_inner_data
        self.assertEqual(router.COMMANDS[1254](save, game29.field(1, 150020), game29, None)[2], 0)
        gear_msg = game29.field(1, 1) + game29.field(2, 7)
        cmd, _, rc = router.COMMANDS[1266](
            save, game29.field(1, 2) + game29.field(3, gear_msg), game29, None
        )
        self.assertEqual((cmd, rc), (1267, 0))
        _, ipay, _ = router.COMMANDS[1258](save, game29.field(1, 3011), game29, None)
        b0 = game29.decode(game29.decode(ipay)[2][0])
        self.assertEqual(b0[3][0], 7)

        # Trigger trap, finish invasion, player war info, top group
        self.assertEqual(router.COMMANDS[1260](save, game29.field(1, 1) + game29.field(2, 150021), game29, None)[2], 1)
        self.assertEqual(router.COMMANDS[1262](save, game29.field(1, 1) + game29.field(2, 1), game29, None)[2], 4)
        self.assertEqual(router.COMMANDS[1275](save, game29.field(1, 10001), game29, None)[2], 0)
        cmd, tpay, rc = router.COMMANDS[1278](save, b'', game29, None)
        self.assertEqual((cmd, rc), (1279, 0))
        self.assertEqual(len(game29.decode(tpay)[2]), 19)

        # GM controls
        desc = ow_endless.gm_describe(save.data)
        self.assertTrue(desc['available'])
        ow_endless.gm_apply(save.data, 'endless_select_type', 2)
        ow_endless.gm_apply(save.data, 'ow_endless_group', 34)
        ow_endless.gm_apply(save.data, 'ow_endless_temperature', 180)
        desc2 = ow_endless.gm_describe(save.data)
        self.assertEqual(desc2['select_type'], 2)
        self.assertEqual(desc2['group_level'], 34)
        self.assertEqual(desc2['temperature'], 180)
        _, current, _ = entry_snapshots.gameplay_entry(1251, save, {}, game29, lambda *a: None)
        self.assertEqual(game29.decode(current)[22], [180])
        ow_endless.gm_apply(save.data, 'ow_endless_reset', True)
        self.assertEqual(ow_endless.gm_describe(save.data)['score'], 0)


if __name__ == '__main__':
    unittest.main()
