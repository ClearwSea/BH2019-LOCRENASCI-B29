import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import game29
from save29 import Save
from modules29 import endless, ow_endless, presets_gm

T1 = 1767600000
T2 = T1 + 8 * 86400
T3 = T2 + 8 * 86400

class AbyssPeriods(unittest.TestCase):
    def state(self, level):
        return {'uid': 1, 'main': {'level': level}, 'avatars': [], 'weapons': [], 'stigmata': []}

    def test_level_boundaries_and_locked_requests(self):
        for level, expected in [(1, None), (24, None), (25, 11), (55, 11), (56, 21), (69, 21), (70, 31), (80, 31), (81, None)]:
            for module in (endless, ow_endless):
                with self.subTest(level=level, module=module.__name__):
                    state = self.state(level)
                    rt, group, _ = module._ensure_runtime(state, T1)
                    self.assertEqual(None if group is None else group['groupLevel'], expected)
                    if expected is None:
                        self.assertNotIn('endless_runtime', state)
                        self.assertNotIn('ow_endless_runtime', state)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'save.json'
            path.write_text(json.dumps(self.state(24)), encoding='utf8')
            save = Save(path)
            self.assertEqual(endless.select_type(save, game29.field(1, 2), game29, None)[2], 1)
            self.assertEqual(endless.data(save, b'', game29, None)[2], 1)
            self.assertEqual(ow_endless.data(save, b'', game29, None)[2], 2)
            self.assertEqual(save.reload(), self.state(24))

    def test_level_upgrade_rollover_and_previous_reward(self):
        for module, key, metric in [(endless, 'endless_runtime', 'max_progress'), (ow_endless, 'ow_endless_runtime', 'max_score')]:
            with self.subTest(module=module.__name__):
                s = self.state(55)
                rt, _, _ = module._ensure_runtime(s, T1)
                rt[metric] = 5
                s['main']['level'] = 56
                self.assertEqual(module._ensure_runtime(s, T1)[1]['groupLevel'], 11)
                self.assertEqual(rt[metric], 5)
                rt, group, _ = module._ensure_runtime(s, T2)
                self.assertEqual(group['groupLevel'], 21)
                self.assertEqual(rt['last_reward']['group_level'], 11)
                self.assertEqual(rt['last_reward']['progress_or_score'], 5)
                self.assertEqual(rt['last_reward']['reward_id'], 41102)
                rt[metric] = 7
                s['main']['level'] = 70
                rt, group, _ = module._ensure_runtime(s, T3)
                self.assertEqual(group['groupLevel'], 31)
                self.assertEqual(rt['last_reward']['group_level'], 21)
                self.assertEqual(rt['last_reward']['progress_or_score'], 7)

    def test_legacy_mismatch_and_gm_groups(self):
        for module, option, metric in [(endless, 'endless_group', 'max_progress'), (ow_endless, 'ow_endless_group', 'max_score')]:
            with self.subTest(module=module.__name__):
                s = self.state(80)
                rt, _, _ = module._ensure_runtime(s, T1)
                rt[metric] = 9
                s['main']['level'] = 55
                self.assertEqual(module._ensure_runtime(s, T1)[1]['groupLevel'], 31)
                self.assertEqual(rt[metric], 9)
                rt, group, _ = module._ensure_runtime(s, T2)
                self.assertEqual(group['groupLevel'], 11)
                self.assertEqual(rt['last_reward']['group_level'], 31)
                with patch.object(module.time, 'time', return_value=T2):
                    module.gm_apply(s, option, 12)
                    self.assertEqual(rt['group'], 12)
                    with self.assertRaises(ValueError): module.gm_apply(s, option, 31)
                    self.assertEqual(module._ensure_runtime(s, T2)[1]['groupLevel'], 12)

    def test_last_reward_first_and_restart_for_both_modes(self):
        for selected in (1, 2):
            with self.subTest(selected=selected), tempfile.TemporaryDirectory() as td:
                s = self.state(55)
                old, _, _ = endless._ensure_runtime(s, T1)
                ow, _, _ = ow_endless._ensure_runtime(s, T1)
                old.update(select_type=selected, max_progress=4)
                ow['max_score'] = 5000
                s['main']['level'] = 56
                path = Path(td) / 'save.json'
                path.write_text(json.dumps(s), encoding='utf8')
                with patch.object(endless.time, 'time', return_value=T2):
                    response = endless.last_reward(Save(path), b'', game29, None)
                    decoded = game29.decode(response[1])
                    self.assertEqual(response[2], 0)
                    self.assertEqual(decoded[3][0], 11)
                    self.assertEqual(decoded[5][0], 4 if selected == 1 else 5000)
                    self.assertEqual(decoded[10][0], selected)
                    after = Save(path).reload()
                    self.assertEqual(after['endless_runtime']['group'], 21)
                    self.assertEqual(after['ow_endless_runtime']['group'], 21)
                    self.assertEqual(endless.last_reward(Save(path), b'', game29, None)[1], response[1])

    def test_no_cross_mode_reward_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            s = self.state(55)
            old, _, _ = endless._ensure_runtime(s, T1)
            old.update(select_type=2, last_reward={'group_level': 11})
            path = Path(td) / 'save.json'
            path.write_text(json.dumps(s), encoding='utf8')
            with patch.object(endless.time, 'time', return_value=T1):
                self.assertEqual(game29.decode(endless.last_reward(Save(path), b'', game29, None)[1]), {1: [0]})

    def test_read_order_and_same_bracket_gm_survives_rollover(self):
        results = []
        for first in ('reward', 'status', 'old_data', 'ow_data'):
            with tempfile.TemporaryDirectory() as td:
                s = self.state(55)
                old, _, _ = endless._ensure_runtime(s, T1)
                ow, _, _ = ow_endless._ensure_runtime(s, T1)
                old.update(group=12, max_progress=4, select_type=2)
                ow.update(group=12, max_score=5000)
                path = Path(td) / 'save.json'
                path.write_text(json.dumps(s), encoding='utf8')
                with patch.object(endless.time, 'time', return_value=T2):
                    if first == 'status': endless.status(Save(path), b'', game29, None)
                    if first == 'old_data': endless.data(Save(path), b'', game29, None)
                    if first == 'ow_data': ow_endless.data(Save(path), b'', game29, None)
                    reply = endless.last_reward(Save(path), b'', game29, None)
                    after = Save(path).reload()
                    self.assertEqual(after['endless_runtime']['group'], 12)
                    self.assertEqual(after['ow_endless_runtime']['group'], 11)  # 5000 points falls below retention
                    results.append(reply[1])
        self.assertTrue(all(result == results[0] for result in results))

    def test_invalid_saved_group_never_invents_previous_reward(self):
        for module, metric in ((endless, 'max_progress'), (ow_endless, 'max_score')):
            s = self.state(55)
            rt, _, _ = module._ensure_runtime(s, T1)
            rt.update(group=999, **{metric: 4})
            with self.assertRaises(ValueError): module._ensure_runtime(s, T2)
            self.assertEqual(rt[metric], 4)
            self.assertNotIn('last_reward', rt)

    def test_locked_legacy_save_and_gm_do_not_discard_progress(self):
        s = self.state(80)
        old, _, _ = endless._ensure_runtime(s, T1)
        ow, _, _ = ow_endless._ensure_runtime(s, T1)
        old.update(progress=24, max_progress=24)
        ow['max_score'] = 9000
        s['main']['level'] = 24
        before = json.loads(json.dumps(s))
        self.assertIsNone(endless._ensure_runtime(s, T2)[0])
        self.assertIsNone(ow_endless._ensure_runtime(s, T2)[0])
        self.assertEqual(s, before)
        s['main']['level'] = 55
        with patch.object(endless.time, 'time', return_value=T1):
            with self.assertRaises(ValueError):
                endless.gm_apply(s, 'endless_group', 11)
        self.assertEqual(old['progress'], 24)
        self.assertEqual(old['group'], 31)

    def test_empty_legacy_group_repaired_but_active_group_preserved(self):
        for module, key, active_key in ((endless, 'endless_runtime', 'active'),
                                        (ow_endless, 'ow_endless_runtime', 'active_battle')):
            for active in (False, True):
                with self.subTest(module=module.__name__, active=active):
                    s = self.state(80)
                    rt, _, _ = module._ensure_runtime(s, T1)
                    s['main']['level'] = 25
                    if active: rt[active_key] = {'stage': 1}
                    rt, group, _ = module._ensure_runtime(s, T1)
                    self.assertEqual(group['groupLevel'], 31 if active else 11)
                    if active:
                        self.assertEqual(rt[active_key], {'stage': 1})
                        with patch.object(module.time, 'time', return_value=T1):
                            desc = module.gm_describe(s)
                        self.assertEqual([x['group_level'] for x in desc['tiers']], [11, 12, 13, 14])

    def test_base_reward_full_stack_defers_excess_and_retry_survives_restart(self):
        limit = presets_gm.ROWS['MaterialData'][7282]['quantityLimit']
        for module, key, metric, amount, mode in (
            (endless, 'endless_runtime', 'max_progress', 4, 1),
            (ow_endless, 'ow_endless_runtime', 'max_score', 6000, 2),
        ):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                s = self.state(55)
                s.update(materials=[{'id': 7282, 'num': limit}])
                rt, _, _ = module._ensure_runtime(s, T1)
                rt[metric] = amount
                path = Path(td) / 'save.json'
                path.write_text(json.dumps(s), encoding='utf8')
                with patch.object(endless.time, 'time', return_value=T1):
                    before = Save(path).reload()
                    success = module.take_base_reward(Save(path), b'', game29, None)
                    self.assertEqual(success[2], 0)
                    wire = game29.decode(success[1])
                    self.assertEqual(wire[5], [mode])
                    self.assertEqual(wire[4], [41014, 41015])
                    self.assertEqual(len(wire[3]), 2)
                    self.assertEqual(wire[3][1], b"")
                    for blob, (iid, count) in zip(wire[3], [(9001, 3)]):
                        reward = game29.decode(blob)
                        self.assertEqual(set(reward), {7})
                        self.assertEqual(game29.decode(reward[7][0]), {1:[iid], 2:[1], 3:[count]})
                    saved = Save(path).reload()
                    self.assertEqual(saved[key]['reward_progress'], amount)
                    self.assertEqual(next(x['num'] for x in saved['materials'] if x['id'] == 7282), limit)
                    self.assertEqual(saved['mission_pending']['items'][0]['id'], 7282)
                    self.assertEqual(next(x['num'] for x in saved['materials'] if x['id'] == 9001), 3)
                    retry = module.take_base_reward(Save(path), b'', game29, None)
                    self.assertEqual(retry[2], 0)
                    self.assertNotIn(4, game29.decode(retry[1]))
                    self.assertEqual(Save(path).reload(), saved)

    def test_dirac_7500_actual_claim_and_next_tier(self):
        with tempfile.TemporaryDirectory() as td, patch.object(endless.time, "time", return_value=T1):
            path = Path(td) / "save.json"
            state = self.state(80)
            state["materials"] = []
            rt, _, _ = ow_endless._ensure_runtime(state, T1)
            rt.update(score=7500, max_score=7500, finish_monster_group_list=[104,101,105,2303,102,121])
            path.write_text(json.dumps(state), encoding="utf8")

            def claim():
                cmd, body, rc = endless.take_base_reward(Save(path), bytes.fromhex("0802"), game29, None)
                self.assertEqual((cmd, rc), (1202, 0))
                return game29.decode(body)

            wire = claim()
            self.assertEqual((wire[2], wire[4], wire[5]), ([6000], [43701,43702], [2]))
            self.assertEqual([game29.decode(game29.decode(b)[7][0]) for b in wire[3]],
                             [{1:[9001],2:[1],3:[5]}, {1:[7284],2:[1],3:[1]}])
            saved = Save(path).reload()
            self.assertEqual({v["id"]:v["num"] for v in saved["materials"]}, {9001:5,7284:1})
            self.assertEqual(claim(), {1:[0],2:[6000],5:[2]})
            self.assertEqual(Save(path).reload(), saved)
            saved["ow_endless_runtime"].update(score=9000, max_score=9000)
            path.write_text(json.dumps(saved), encoding="utf8")
            next_tier = claim()
            self.assertEqual(next_tier[2], [9000])
            self.assertEqual(len(next_tier[3]), 1)
            item = game29.decode(game29.decode(next_tier[3][0])[7][0])
            self.assertEqual(item[3], [18])

    def test_floor_reward_resource_limit_preserves_battle_for_retry(self):
        with tempfile.TemporaryDirectory() as td:
            s = self.state(55)
            s['main'].update(scoin=200, hcoin=0xffffffff)
            rt, _, _ = endless._ensure_runtime(s, T1)
            rt.update(progress=4, max_progress=4, active={'floor': 5})
            path = Path(td) / 'save.json'
            path.write_text(json.dumps(s), encoding='utf8')
            body = game29.field(1, 1)
            with patch.object(endless.time, 'time', return_value=T1):
                before = Save(path).reload()
                self.assertEqual(endless.end(Save(path), body, game29, None)[2], 1)
                self.assertEqual(Save(path).reload(), before)
                before['main']['hcoin'] -= 10
                path.write_text(json.dumps(before), encoding='utf8')
                reply = endless.end(Save(path), body, game29, None)
                self.assertEqual(reply[2], 0)
                saved = Save(path).reload()
                self.assertEqual(saved['main']['scoin'], 1200)
                self.assertEqual(saved['main']['hcoin'], 0xffffffff)
                self.assertEqual(saved['endless_runtime']['progress'], 5)
                self.assertEqual(endless.end(Save(path), body, game29, None)[1], reply[1])
                self.assertEqual(Save(path).reload(), saved)

if __name__ == '__main__': unittest.main()
