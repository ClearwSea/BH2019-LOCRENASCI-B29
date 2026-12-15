import unittest
from copy import deepcopy
from unittest.mock import patch

import game29 as c
from modules29 import endless, ow_endless as sea, sea_war as war
from test_ow_endless import DummySave, _make_state


class War(unittest.TestCase):
    def setUp(self):
        self.now = 1797324871
        clock = patch.object(sea.time, 'time', return_value=self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.s = _make_state()
        self.uid = self.s['uid']
        self.shared = endless._ensure_runtime(self.s)[0]
        self.shared['current_mode'] = 2
        rt, g, _ = sea._ensure_runtime(self.s)
        self.rt = rt
        self.cfg = sea.INVADES_BY_HARD[3]
        rt.update(score=9000, max_score=9000)
        rows = list(sea._ow_opponents(self.uid, rt, g, self.now))
        self.ranks = endless.ranking(self.uid, 9000, rt['score_time'], rows)
        self.near = [k for k in self.ranks if 0 < abs(self.ranks[k]-self.ranks[self.uid]) <= 3]
        self.far = next(k for k in self.ranks if abs(self.ranks[k]-self.ranks[self.uid]) > 3)
        self.save = DummySave(self.s)

    def fire(self, uid, avatars=(101,), preset=43):
        f = c.field
        select = f(1, preset) + b''.join(f(2, k) for k in avatars)
        return sea.use_item(self.save, f(1, war.ITEM) + f(2, uid) + f(3, select), c, None)[2]

    def test_native_send(self):
        target = self.near[0]
        self.assertEqual(self.fire(self.uid), 4)
        self.assertEqual(self.fire(target, (101,101)), 3)
        self.assertEqual(self.fire(target, preset=1), 8)
        self.assertEqual(self.fire(self.far), 6)
        self.assertEqual(self.fire(target), 0)
        self.assertEqual(self.fire(target), 2)
        self.assertEqual([k for k,_,_ in sea.changes(self.save, c, 0, True)], [1253,1277,1277,1274])
        rt = self.s['ow_endless_runtime']
        self.assertEqual(rt['items']['150010'], 0)
        self.assertEqual(len(war.roster(rt, self.uid)[target]['invasions']), 1)
        f = c.field
        for _ in range(2):
            self.assertEqual(sea.finish_monster_group(self.save, f(1,121), c, None)[2], 0)
        self.assertEqual(self.s['ow_endless_runtime']['items']['150010'], 1)
        self.assertEqual(self.fire(target), 7)
        self.assertEqual(self.s['ow_endless_runtime']['items']['150010'], 1)

    def test_both_clocks_and_shared_protection(self):
        self.rt['sea_seconds'] = 179
        for offset in [0, 20, 4200]:
            endless.heartbeat(self.save, 'login', self.now + offset)
        rt = self.s['ow_endless_runtime']
        self.assertEqual(rt['sea_seconds'], 199)
        self.assertEqual(len(rt['invasions']), 1)
        self.assertEqual(rt['score'], 9000)
        self.assertEqual(len(self.s['endless_runtime']['incoming_times']), 1)
        self.assertFalse(war.limits.eligible(self.s['endless_runtime'], 70003))
        rt['score'] = 1200
        rt['sea_seconds'] += 7200
        for _ in range(2):
            war.settle(rt, self.uid, rt, self.now + 11400)
        self.assertEqual((rt['score'], rt['max_score']), (0, 9000))
        self.assertEqual(war.clear(rt, self.uid, rt, rt['invasions'][0], self.now+11401), 1200)
        self.assertEqual((rt['score'], rt['max_score']), (1200, 9000))

    def test_peace_and_rivals(self):
        self.rt['sea_seconds'] = 300
        self.shared['interaction_mode'] = 'peace'
        war.act(self.rt, self.shared, self.uid, self.now, self.cfg, 7200)
        self.assertFalse(self.rt['war_info_list'])
        self.shared.update(interaction_mode='standard', safe_until=500)
        war.act(self.rt, self.shared, self.uid, self.now, self.cfg, 7200)
        self.assertFalse(self.rt['invasions'])
        self.assertNotEqual(self.rt['war_info_list'][-1]['target_id'], self.uid)
        self.assertNotEqual(self.rt['war_info_list'][-1]['uid'], self.uid)

    def test_response_windows(self):
        for kind, penalty, pending in [('普通', 2000, False), ('佛系', 2000, True), ('冲榜', 0, False)]:
            rt = deepcopy(self.rt)
            uid = self.near[0]
            b = war.roster(rt, self.uid)[uid]
            b['kind'] = kind
            self.assertEqual(war.launch(rt, self.uid, self.uid, uid, self.now, self.cfg, 7200)[0], 0)
            start = b['score']
            war.settle(rt, uid, b, self.now+7200)
            self.assertEqual(b['score'], start-min(start, penalty))
            war.settle(rt, uid, b, self.now+10000)
            self.assertEqual(bool(b['invasions']), pending)
            if not pending:
                self.assertEqual(b['score'], start)


    def test_revenge_and_leaders(self):
        target = self.near[0]
        bot = war.roster(self.rt, self.uid)[target]
        bot.update(kind='复仇', pinned=True)
        self.assertEqual(war.launch(self.rt, self.uid, self.uid, target, self.now, self.cfg, 7200)[0], 4)
        bot['pinned'] = False
        self.assertEqual(war.launch(self.rt, self.uid, self.uid, target, self.now, self.cfg, 7200)[0], 0)
        self.rt['sea_seconds'] = 181
        war.act(self.rt, self.shared, self.uid, self.now+181, self.cfg, 7200)
        self.assertEqual(self.rt['invasions'][0]['invader_id'], target)
        self.assertNotIn('revenge', bot)

    def test_no_duplicate_issuance_or_period_carry(self):
        self.rt['finish_monster_group_list'] = [121, 122, 123, 124]
        for _ in range(2):
            sea._ensure_runtime(self.s)
        self.assertEqual(self.rt['items']['150010'], 5)
        self.rt['sea_seconds'] = 300
        war.act(self.rt, self.shared, self.uid, self.now, self.cfg, 7200)
        self.assertTrue(self.rt['invasions'])
        self.shared['current_mode'] = 1
        endless.heartbeat(self.save, 'login', self.now+42)
        self.assertEqual(self.rt['sea_seconds'], 300)
        self.shared['current_mode'] = 2
        next_id = self.rt['next_unique_id']
        rt, _, _ = sea._ensure_runtime(self.s, self.rt['end'])
        self.assertEqual((rt['items']['150010'], rt['invasions'], rt['next_unique_id']), (1, [], next_id))

    def test_live_ranking_only_on_board(self):
        self.rt['sea_seconds'] = 180
        war.act(self.rt, self.shared, self.uid, self.now, self.cfg, 7200)
        self.rt['sea_seconds'] += 7200
        war.settle(self.rt, self.uid, self.rt, self.now+7200)
        before = deepcopy(self.rt)
        self.assertNotIn(1252, [x[0] for x in sea.changes(self.save, c, 1, False)])
        packet = sea.changes(self.save, c, 1, False, refresh=True)[-1]
        self.assertEqual(packet[0], 1252)
        me = c.decode(c.decode(packet[1])[8][0])
        self.assertEqual((me[2], me[7]), ([7000], [9000]))
        self.assertEqual(before, self.rt)
        self.rt['active_battle'] = {'battle_id': 21}
        self.assertNotIn(1252, [x[0] for x in sea.changes(self.save, c, 1, False, refresh=True)])

    def test_native_three_suits_and_six_conditions(self):
        import json
        catalog = {'growth': json.loads((sea._FIXTURES / 'growth_catalog.json').read_bytes())}
        avatars = [dict(id=i, level=80, star=5) for i in (212, 103, 111, 101, 201, 401, 402, 213, 301, 302)]
        self.assertEqual(war.team_buffs(43, [212, 103, 111], avatars, catalog), [139, 147])
        for preset, (_, first, second, _, _) in war.CONDITIONS.items():
            team = [first[0], second[0], 401, 402, 212, 111]
            self.assertEqual(war.team_buffs(preset, team, avatars, catalog), list(war.BUFFS[preset]))

    def test_gm_reselect_budget_pause_and_rollover(self):
        self.shared.update(interaction_time=950, incoming_times=[40], safe_until=940,
                           bombs=[dict(uid=900000001, target_uid=self.uid, item_id=70003,
                                       planted=self.now, deadline=1300)])
        endless.gm_apply(self.s, 'endless_interaction', 'light')
        self.assertFalse(war.limits.eligible(self.shared, 150010))
        endless.heartbeat(self.save, 'a', self.now)
        endless.heartbeat(self.save, 'a', self.now+60)
        shared = self.s['endless_runtime']
        self.assertEqual(shared['bombs'][0]['deadline'] - shared['interaction_time'], 350)
        endless.gm_apply(self.s, 'endless_reselect', shared['begin'])
        self.assertEqual(shared['incoming_times'], [40])
        self.assertEqual(shared['interaction_mode'], 'light')
        self.assertNotIn('sample_at', shared)
        shared['current_mode'] = 2
        endless.gm_apply(self.s, 'endless_interaction', 'peace')
        self.assertEqual(self.fire(self.near[0]), 9)
        self.assertEqual(self.s['ow_endless_runtime']['items']['150010'], 1)
        self.assertEqual(shared['incoming_times'], [40])
        shared['active'] = {'floor': 1}
        with self.assertRaises(ValueError):
            endless.gm_apply(self.s, 'endless_interaction', 'standard')
        shared['active'] = None
        shared = endless._ensure_runtime(self.s, shared['end'])[0]
        self.assertEqual(shared['interaction_mode'], 'peace')
        self.assertFalse(shared.get('incoming_times'))
