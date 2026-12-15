import json
import unittest
from unittest.mock import patch

import game29 as c
from modules29 import ow_endless as sea, sea_sim
from test_ow_endless import DummySave, _make_state


class Sea(unittest.TestCase):
    def test_all_maps(self):
        seen = set()
        pairs = 0
        for level, group in sea.GROUPS_BY_LEVEL.items():
            for bc in sea.BATTLE_CONFIGS_BY_SCORE_ID[1000 + group['groupHardLevel']]:
                entry = dict(begin=100000, end=359200, group=level, battle_config_id=bc['battleConfigID'])
                seen.add(entry['battle_config_id'])
                pairs += 1
                def rows(state, now):
                    return list(sea._ow_opponents(555, state, group, now))
                direct = dict(entry, score=99999)
                result = rows(direct, entry['end'])
                rows(entry, 270000)
                snap = json.loads(json.dumps(entry))
                rows(entry, 240000)
                self.assertEqual(snap, entry)
                self.assertEqual(rows(snap, entry['end']), result)
                self.assertEqual(snap['sea_bots'], direct['sea_bots'])
                path = sea_sim.route(sea.AREA_SCORE_CONFIGS[bc['areaScoreConfigID']])
                self.assertEqual(len(set(path)), len(path))
                cap = sea._max_bracket_score(bc, group)
                self.assertEqual(len(set(x[0] for x in result)), 19)
                self.assertEqual(sum(x[2] == cap for x in result), 2 if level == 35 else 0)
                for b in snap['sea_bots']:
                    seq = b['finish_monster_group_list']
                    self.assertEqual(seq, path[:len(seq)])
                    self.assertEqual(b['score'], sum(sea.MONSTER_GROUP_SCORES[k] for k in seq)
                                     + b.get('boss_extra_score', 0))
                    self.assertLessEqual(b['score'], cap)
        self.assertEqual((pairs, len(seen)), (388, 239))

    def test_replay(self):
        save = DummySave(_make_state())
        rt, g, now = sea._ensure_runtime(save.data)
        rt.update(battle_config_id=31007, group=31)
        f = c.field
        def clear(gid, bonus):
            return sea.finish_monster_group(save, f(1, gid) + f(3, bonus), c, None)[2]
        for gid in sea_sim.route(sea.AREA_SCORE_CONFIGS[1003]):
            self.assertEqual(clear(gid, 930 if gid == 124 else 0), 0)
        self.assertEqual(clear(124, 949), 0)
        self.assertEqual(save.data['ow_endless_runtime']['score'], 51849)
        self.assertNotEqual(clear(131, 1000), 0)
        before = save.data['ow_endless_runtime']['score_time']
        with patch.object(sea.time, 'time', return_value=now+5):
            self.assertEqual(clear(124, 850), 0)
        rt = save.data['ow_endless_runtime']
        self.assertEqual((rt['score_time'], rt['score'], rt['max_score']), (before, 51849, 51849))
        self.assertEqual(sea.old_endless.ranking(555, 100, 30, [(1, 'earlier', 100, 20),
                                                                (2, 'later', 100, 40)])[555], 2)

    def test_binding_and_return(self):
        save = DummySave(_make_state())
        f = c.field
        rt, _, _ = sea._ensure_runtime(save.data)
        rt.update(score=0, max_score=1500, invasions=[dict(id=71, invader_id=900000003,
                  active_time=rt['begin'], invasion_id=43, sub_score=1500, battle_id=0)])
        def report(bid):
            return sea.report_data(save, f(1, 1) + f(2, f(1, 71) + f(2, bid)), c, None)[2]
        def finish(bid):
            return sea.finish_invasion_monster(save, f(1, 71) + f(2, bid) + f(3, 'tx'), c, None)[2]
        self.assertNotEqual(report(999), 0)
        self.assertEqual(report(16), 0)
        self.assertEqual(report(16), 0)
        self.assertNotEqual(report(17), 0)
        self.assertNotEqual(finish(16), 0)
        sea.stage_inner_data(save, f(1, 3013), c, None)
        self.assertNotEqual(finish(16), 0)
        sea.battle_begin(save, f(1, 16) + f(5, 'tx'), c, None)
        sea.battle_end(save, f(1, 16) + f(6, 1) + f(11, 'tx'), c, None)
        self.assertNotEqual(finish(17), 0)
        self.assertEqual(finish(16), 0)
        self.assertEqual(finish(16), 4)
        rt = save.data['ow_endless_runtime']
        self.assertEqual((rt['score'], rt['max_score'], rt['invasions']), (1500, 1500, []))
