"""Cross-period choice, delayed rewards, battle receipts and Dirac Sea consumables."""
from copy import deepcopy
from datetime import datetime
from unittest.mock import patch

from game29 import CODEC as c, decode
from modules29 import endless, local_modes, ow_endless as sea, sea_war, story_missions
from test_battle132 import CampaignCase, f, fields


def at(day):
    return int(datetime(2026, 12, day, 6, tzinfo=local_modes.ZONE).timestamp())


def material(state, mid):
    return sum(x['num'] for x in state['materials'] if x['id'] == mid)


class Abyss133(CampaignCase):
    def setUp(self):
        super().setUp()
        self.clock = self.enterContext(patch.object(endless.time, 'time', return_value=at(14)))

    def enter(self, mode):
        self.assertEqual(endless.enter(self.save, mode, c, self.catalog)[2], 0)

    def status(self):
        self.assertEqual(endless.status(self.save, b'', c, self.catalog)[2], 0)
        return self.restart()

    def sea(self):
        return self.restart()['ow_endless_runtime']

    def test_rollback_respects_both_choice_and_reselection(self):
        self.enter(1)
        self.clock.return_value = at(13)
        for cmd, req in [(1254, fields(150001)), (513, fields(101, 3011, 301)), (1201, fields(2))]:
            self.send(cmd, req, 1)
        state = self.restart()
        begin = state['endless_runtime']['begin']
        endless.gm_apply(state, 'endless_reselect', begin)
        self.save.commit()
        for cmd in (141, 1254):
            self.send(cmd, fields(101), 1)
        self.assertTrue(self.restart()['endless_runtime']['reselect_pending'])
        self.enter(2)
        self.send(1268, fields(3), 1)
        self.send(1268, f(1, 1) + f(1, 2), 1)
        self.assertEqual(self.restart()['endless_runtime']['begin'], begin)

    def test_reservation_only_period_does_not_promote_unselected_sea(self):
        original = self.path.read_bytes()
        for lag in (False, True):
            self.clock.return_value = at(14)
            self.path.write_bytes(original)
            self.restart()
            self.enter(2)
            s = self.restart()
            s['ow_endless_runtime'].update(score=51849, max_score=51849, reward_progress=18000)
            endless.gm_apply(s, 'endless_reselect', s['endless_runtime']['begin'])
            self.save.commit()
            self.enter(1)
            self.send(1268, fields(2))
            self.clock.return_value = at(17)
            if not lag:
                self.status()
            self.send(1268, fields(1))
            self.assertEqual(self.sea()['begin'], endless._period_window(at(17))[0])
            self.clock.return_value = at(21)
            for _ in range(2):
                result = self.status()
                self.assertEqual(result['endless_runtime']['current_mode'], 1)
                self.assertEqual(result['ow_endless_runtime']['group'], 31)
                self.assertEqual((result['main']['hcoin'], material(result, 9001)),
                                 (s['main']['hcoin'], material(s, 9001)))

    def test_reverse_queue_full_wallet_and_duplicate_old_delivery(self):
        self.clock.return_value = at(21)
        s = self.status()
        old, new = [endless._period_window(at(d))[0] for d in (14, 17)]
        rid = sea.GROUPS_BY_LEVEL[31]['promoteRewardID']
        s['abyss_payouts'] = {str(new): [2, rid], str(old): [2, rid]}
        s['main']['hcoin'] = 0xffffffff - 10
        before = material(s, 9001)
        self.save.commit()
        s = self.status()
        self.assertEqual((s['abyss_paid_period'], s['abyss_payouts']), (new, {}))
        self.assertEqual((s['main']['hcoin'], s['mission_pending']['hcoin']), (0xffffffff, 230))
        s['abyss_payouts'][str(old)] = [2, rid]
        self.save.commit()
        s = self.status()
        self.assertEqual((s['abyss_paid_period'], s['mission_pending']['hcoin']), (new, 230))
        self.assertEqual(material(s, 9001), before + 30)
        s['main']['hcoin'] -= 300
        story_missions.repair_rewards(s, c)
        self.save.commit()
        s = self.status()
        story_missions.repair_rewards(s, c)
        self.assertEqual(s['main']['hcoin'], 0xffffffff - 70)
        self.assertNotIn('mission_pending', s)

    def test_gm_rejects_active_reset_and_exit_clears_unfinished_encounter(self):
        self.enter(2)
        self.send(513, fields(101, 3011, 301))
        self.send(1270, fields(1))
        s = self.restart()
        for module, key, value in [
            (endless, 'endless_reset', True), (endless, 'endless_reselect', s['endless_runtime']['begin']),
            (sea, 'ow_endless_reset', True), (sea, 'ow_endless_group', 31),
            (sea, 'ow_endless_battle_config', s['ow_endless_runtime']['battle_config_id'])
        ]:
            with self.assertRaises(ValueError):
                module.gm_apply(s, key, value)
        self.send(515, f(1, 2) + f(6, 301))
        s = self.restart()
        self.assertFalse(endless._in_battle(s, s['endless_runtime']))
        sea.gm_apply(s, 'ow_endless_reset', True)
        self.assertNotIn('stage_map', s['ow_endless_runtime'])

    def test_no_consume_when_attack_cannot_land_and_due_event_settles_before_rollover(self):
        self.clock.return_value = 1797324871
        self.enter(2)
        s = self.restart()
        uid = s['uid']
        rt, group, now = sea._ensure_runtime(s)
        rt.update(score=9000, max_score=9000)
        near = rt['end'] - 600
        rows = list(sea._ow_opponents(uid, rt, group, near))
        ranking = endless.ranking(uid, 9000, rt['score_time'], rows)
        target = next(k for k, *_ in rows if 0 < abs(ranking[k] - ranking[uid]) <= 3
                      and not sea_war.roster(rt, uid)[k].get('pinned'))
        self.save.commit()
        self.clock.return_value = near
        self.send(1254, fields(150010, target, fields(43, 101)), 9)
        self.assertEqual(self.sea()['items']['150010'], 1)
        rt['invasions'] = [dict(id=71, invader_id=target, invasion_id=43, sub_score=0, battle_id=0,
                                amount=2000, deadline=7500, active_time=now+7200)]
        rt['sea_seconds'] = 7500
        for prior_heartbeat in (True, False):
            state = deepcopy(s)
            old = state['ow_endless_runtime']
            if prior_heartbeat:
                sea_war.settle(old, uid, old, old['end'] - 1)
            scores = []

            def capture(state, ledger, *_):
                scores.append(ledger['score'])
                return ledger['group']

            with patch.object(endless, 'settle_season', side_effect=capture):
                new, _, _ = sea._ensure_runtime(state, old['end'])
            # _ensure_runtime rolls the same dictionary in place. Inspect the
            # settled score at the point of ranking, not the reset score.
            self.assertEqual(scores, [7000])
            self.assertEqual(new['invasions'], [])

    def inventory(self):
        rt = self.sea()
        packets = sea.changes(self.save, c, rt.get('sea_seq', 0), True)
        self.assertEqual(packets[0][0], 1253)
        return {decode(row)[1][0]: decode(row)[2][0] for row in decode(packets[0][1])[1]}

    def test_empty_and_duplicate_effects_across_end_and_reentry(self):
        self.enter(2)
        self.send(1254, f(1, 150001) + f(4, 2), 1)
        self.send(1254, fields(150001))
        self.send(1254, fields(150001), 1)
        self.assertEqual(self.inventory()[150001], 1)
        self.send(1270, fields(1))
        self.send(1272, f(1, 1) + f(6, 2))
        self.send(1254, fields(150001))
        self.assertEqual(self.inventory()[150001], 0)
        self.send(1254, fields(150001), 2)
        full = decode(sea.data(self.save, b'', c, self.catalog)[1])
        self.assertNotIn(150001, [decode(item)[1][0] for item in full[11]])
        self.assertEqual([decode(item)[1][0] for item in full[14]], [150001])

    def test_card_zero_on_last_real_switch_only_and_cancel_on_exit(self):
        self.enter(2)
        self.send(1258, fields(3011))

        def toggle(bid, gear, rc=0):
            self.send(1266, fields(2, None, fields(bid, gear)), rc)

        toggle(1, 7, 1)
        for _ in range(2):
            self.send(1254, fields(150020))
        toggle(16, 7, 1)
        toggle(99, 7, 1)
        self.assertEqual(self.inventory()[150020], 2)
        toggle(1, 7)
        toggle(1, 7)
        self.assertEqual(self.inventory()[150020], 1)
        self.assertEqual(decode(self.send(1258, fields(3011))[2][0])[3], [7])
        self.send(1254, fields(150020))
        self.send(515, f(1, 2) + f(6, 301))
        toggle(1, 0, 1)
        self.send(1254, fields(150020))
        toggle(1, 0)
        self.assertEqual(self.inventory()[150020], 0)
        self.assertNotIn(3, decode(self.send(1258, fields(3011))[2][0]))
        self.send(1254, fields(150020), 2)

    def test_trap_identity_limit_cleanse_immunity_and_expiry(self):
        self.enter(2)
        rt = self.sea()
        rt['items'].update({'150021': 4, '150031': 1})
        self.save.commit()
        self.send(1254, fields(150031), 1)
        self.send(1254, fields(150021), 1)
        self.send(1270, fields(1))
        for _ in range(3):
            self.send(1254, fields(150021))
        self.send(1254, fields(150021), 1)
        self.assertEqual(self.inventory()[150021], 1)
        self.send(1260, fields(1, 150022), 1)
        self.send(1260, fields(1, 150021))
        self.send(1260, fields(1, 150021), 1)
        self.assertEqual(self.sea()['effect_items'], [dict(item_id=150031, num=1)])
        self.send(1254, fields(150040))
        self.send(1254, fields(150040), 1)
        self.send(1260, fields(2, 150021))
        self.assertEqual(self.sea()['effect_items'], [dict(item_id=150040, num=1)])
        self.send(1272, f(1, 1) + f(6, 1))
        self.assertEqual(self.sea()['effect_items'], [])
        self.send(1260, fields(3, 150021))
        self.assertEqual(self.sea()['effect_items'], [dict(item_id=150031, num=1)])
        self.assertEqual(self.inventory()[150040], 1)

    def test_route_roster_progress_and_matching_encounter(self):
        self.enter(2)
        self.send(1258, fields(3019), 1)
        for area in range(3011, 3019):
            self.assertIn(2, self.send(1258, fields(area)))
        gid = sea._route(self.sea())[0]
        self.send(1282, f(1, 101) * 2, 2)
        self.send(1282, f(1, 101) + f(1, 0), 2)
        self.send(1282, fields(101))
        self.send(1280, fields(gid + 99999, 30), 2)
        self.send(1280, fields(gid, 30))
        self.send(1280, fields(gid, 29), 2)
        self.send(1270, fields(1, None, gid), 1)
        self.send(1258, fields(3011))
        begin = fields(1, None, gid, 1, 'a')
        for _ in range(2):
            self.send(1270, begin)
        self.send(1270, fields(2), 1)
        self.send(1282, fields(101), 2)
        self.send(1256, fields(gid, fields(201), 0, 1) + f(8, 'a'), 1)
        self.send(1256, fields(gid, None, 0, 1) + f(8, 'b'), 1)
        self.send(1272, f(1, 1) + f(6, 1) + f(11, 'b'), 1)
        self.send(1272, f(1, 2) + f(6, 1) + f(11, 'a'), 1)
        self.assertEqual(self.sea()['active_battle']['transaction_str'], 'a')
        self.assertEqual(self.sea()['score'], 0)
        body = fields(gid, fields(101, 999, 999), 0, 1) + f(8, 'a')
        self.send(1256, body)
        self.send(1256, body)
        end = f(1, 1) + f(6, 1) + f(11, 'a')
        self.send(1272, end)
        self.send(1272, end)
        rt = self.sea()
        self.assertEqual(rt['avatar_list'][0]['level'], 1)
        self.assertEqual(rt['score'], sea.MONSTER_GROUP_SCORES[gid])
        self.send(1258, fields(3018))
        self.send(1270, fields(32))
        self.send(1272, f(1, 32) + f(6, 1))

    def test_delayed_invasion_win_survives_area_read_and_preserves_next_buff(self):
        self.enter(2)
        rt = self.sea()
        rt.update(score=0, max_score=1500, invasions=[dict(id=71, invader_id=900000003,
                  active_time=rt['begin'], invasion_id=43, sub_score=1500, battle_id=0)])
        self.save.commit()
        self.send(1266, fields(1, fields(71, 16)))
        self.send(1258, fields(3013))
        self.send(1254, fields(150001))
        self.send(1270, f(1, 16) + f(5, 'win'))
        self.send(1272, f(1, 16) + f(6, 1) + f(11, 'win'))
        self.send(1258, fields(3013))
        self.send(1254, fields(150004))
        self.send(1270, f(1, 17) + f(5, 'other'))
        self.send(1262, fields(71, 16, 'other'), 1)
        receipt = self.send(1262, fields(71, 16, 'win'))
        self.assertEqual(decode(receipt[4][0])[1], [150001])
        self.send(1262, fields(71, 16, 'win'), 4)
        rt = self.sea()
        self.assertEqual(rt['score'], 1500)
        self.assertEqual(rt['effect_items'], [dict(item_id=150004, num=1)])
        self.assertEqual(rt['active_battle']['battle_id'], 17)

    def test_sea_reward_progress_and_zero_item_on_live_connection(self):
        import frame29
        from test_home_wire import live_client, recv_packet

        self.enter(2)
        rt = self.sea()
        rt.update(score=7500, max_score=7500)
        rt['items']['150020'] = 1
        self.save.commit()
        with live_client(self.path.parent, self.path) as client:
            def read(cmd):
                packet = recv_packet(client)
                self.assertEqual(packet['header']['cmd'], cmd)
                return decode(bytes.fromhex(packet['body_hex']))

            client.sendall(frame29.pack(1201, fields(2)))
            self.assertEqual(read(1202)[4], [43701, 43702])
            self.assertEqual(decode(read(1277)[1][0])[8], [6000])
            read(11)
            self.assertIn(9001, [decode(row)[1][0] for row in read(27)[4]])
            client.sendall(frame29.pack(1201, fields(2)))
            self.assertNotIn(4, read(1202))
            client.sendall(frame29.pack(1254, fields(150020)))
            self.assertEqual(read(1255)[1], [0])
            self.assertIn(fields(150020, 1), read(1253)[1])
            client.sendall(frame29.pack(1266, fields(2, None, fields(1, 7))))
            self.assertEqual(read(1267)[1], [0])
            self.assertIn(fields(150020, 0), read(1253)[1])

    def test_group_report_after_end_replays_only_its_own_effect_and_score(self):
        self.enter(2)
        cfg = sea.BATTLE_CONFIGS_BY_ID[self.sea()['battle_config_id']]
        gid = sea.AREA_SCORE_CONFIGS[cfg['areaScoreConfigID']]['bossGroups'][0]
        begin = fields(29, None, gid, 1)
        end = f(1, 29) + f(8, gid)
        self.send(1270, begin + f(5, 'loss'))
        self.send(1272, end + f(6, 2) + f(11, 'loss'))
        self.send(1256, fields(gid, None, 500, 29) + f(8, 'loss'), 1)
        self.send(1254, fields(150001))
        self.send(1270, begin + f(5, 'win'))
        self.send(1272, end + f(6, 1) + f(11, 'win'))
        self.restart()
        self.send(1254, fields(150004))
        for points in (500, 1000):
            result = self.send(1256, fields(gid, None, points, 29) + f(8, 'win'))
            self.assertEqual(result[5], [sea.MONSTER_GROUP_SCORES[gid] + 500])
            self.assertEqual(decode(result[4][0])[1], [150001])
            self.assertEqual(self.sea()['effect_items'], [dict(item_id=150004, num=1)])
