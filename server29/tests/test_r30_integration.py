"""Cross-module checks using the portable Save and the production dispatch paths."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from game29 import CODEC as c
from save29 import Save
from modules29 import battle_stage, core_login, local_modes, openworld, presets_gm, router, shop29


class Integration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'account.json'
        shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', self.path)
        self.catalog = json.loads((ROOT / 'fixtures/p1_catalog.json').read_text(encoding='utf8'))

    def request(self, cmd, *values, rc=0):
        body = b''.join(c.field(i, v) for i, v in enumerate(values, 1))
        rsp, wire, result = router.dispatch(cmd, Save(self.path), body, c, self.catalog)
        fields = c.decode(wire)
        self.assertEqual((rsp, fields[1], result), (cmd + 1, [rc], rc))
        return fields

    def test_material_limit_entire_star_reward_and_restart(self):
        save = Save(self.path)
        cap = presets_gm.ROWS['MaterialData'][3000]['quantityLimit']
        for stage in save.data['stages'][:3]:
            stage['challenge_index_list'] = [0, 1, 2]
        save.data['materials'] = [{'id': 3000, 'num': cap}]
        coins = save.data['main']['scoin']
        save.commit()
        before = self.path.read_bytes()
        self.request(558, 101, 1, 1, rc=1)
        self.assertEqual(self.path.read_bytes(), before)
        save.data['materials'][0]['num'] -= 5
        save.commit()
        self.assertTrue(self.request(558, 101, 1, 1)[5])
        after = Save(self.path).data
        self.assertEqual(after['main']['scoin'], coins + 2000)
        self.assertEqual(after['materials'][0]['num'], cap)
        self.request(558, 101, 1, 1, rc=2)
        self.assertEqual(after, Save(self.path).data)

    def test_shop_boundary_and_permanent_state(self):
        save = Save(self.path)
        save.data['shop_runtime'] = dict(day='2026-12-13', daily_records={'1:5': 1},
            permanent_records={'9': 1}, offsets={'1': 32}, refresh_counts={'1': 99})
        save.commit()
        for hour, minute, count in [(3, 59, 99), (4, 0, 0)]:
            now = datetime(2026, 12, 14, hour, minute, tzinfo=local_modes.ZONE)
            with patch('time.time', return_value=now.timestamp()):
                self.request(1652)
                rt = Save(self.path).data['shop_runtime']
                self.assertEqual(rt['refresh_counts'].get('1', 0), count)
                self.assertEqual(rt['permanent_records'], {'9': 1})
                self.assertEqual(rt['offsets'], {'1': 32})
                self.assertEqual(bool(rt['daily_records']), bool(count))
                self.request(205, 1, rc=int(bool(count)))
                first = c.decode(self.request(201)[2][0])
                self.assertEqual(first[7], [count or 1])

    def test_legacy_midnight_migration_and_cold_read(self):
        save = Save(self.path)
        save.data['shop_runtime'] = dict(day='2026-12-14', daily_records={'1:5': 1},
                                         refresh_counts={'1': 76})
        save.commit()
        with patch.object(shop29, '_today_str', return_value='2026-12-13'):
            self.request(201)
            self.assertEqual(Save(self.path).data['shop_runtime']['refresh_counts'], {'1': 76})
        with patch.object(shop29, '_today_str', return_value='2026-12-14'):
            self.request(201)
            self.assertEqual(Save(self.path).data['shop_runtime']['refresh_counts'], {})

    def test_line_gate_consistent_on_read_and_entry(self):
        save = Save(self.path)
        save.data['stages'].append({'id': 214601, 'progress': 1})
        for unlock in (0, 1):
            save.data['stages'][0]['progress'] = unlock
            save.commit()
            before = self.path.read_bytes()
            rows = c.decode(core_login.stage_data(save, c.field(1, 214602), c)[1])
            self.assertEqual(2 in rows, bool(unlock))
            self.assertEqual(before, self.path.read_bytes())
            self.request(43, 214602, 501, rc=0 if unlock else 2)
            if not unlock:
                self.assertEqual(before, self.path.read_bytes())

    def test_trial_material_activation_and_expiration(self):
        save = Save(self.path)
        save.data['materials'] = [{'id': 110000, 'num': 2}]
        save.commit()
        with patch('time.time', return_value=1800000000):
            self.request(683, 1, rc=4)
            self.request(683, 110102, rc=3)
            trial = self.request(683, 110101)[2]
            self.assertEqual(c.decode(trial[0])[2], [1800000000 + 7 * 86400])
            self.assertEqual(c.decode(trial[0])[3], [1])
            self.assertEqual(c.decode(self.request(685)[2][0]),
                             {1: [110101], 2: [1800000000 + 7 * 86400], 3: [0]})
            self.request(683, 110101, rc=2)
            self.assertEqual(Save(self.path).data['materials'][0]['num'], 1)
            body = c.field(1, 10101) + c.field(5, 110101)
            self.assertEqual(router.dispatch(43, Save(self.path), body, c, self.catalog)[2], 0)
        with patch('time.time', return_value=1800000000 + 7 * 86400):
            self.assertNotIn(2, self.request(685))
            self.assertEqual(router.dispatch(43, Save(self.path), body, c, self.catalog)[2], 5)

    def test_mecha_thresholds_and_restart(self):
        for score, rating in [(10000, 1), (9999, 2), (5000, 3), (3000, 4), (2999, 5)]:
            self.request(1625)
            result = self.request(1627, 1, 1, score)
            self.assertEqual(result[3], [rating])
            self.assertTrue(result[2])
            info = c.decode(self.request(1635)[2][0])
            self.assertEqual((info[2], info[3]), ([5 - rating], [rating]))
            self.request(1627, 1, 1, score, rc=2)
        self.request(1625, rc=4)

    def test_hunt_uses_only_matching_activity_evidence(self):
        self.request(1720, 1, 10011, rc=4)
        self.request(1725, 1, rc=1)
        save = Save(self.path)
        ow = openworld._ensure_ow(save.data)
        ids = battle_stage.R30_RULES['maps']['111']['phases']['2001']
        ow['maps']['111'] = {'boss_hunt': dict(phase_id=2001, killed_boss_id_list=ids,
            boss_list=[dict(boss_id=i, min_kill_time=500) for i in ids])}
        save.commit()
        self.request(1720, 111, 10011, rc=5)
        self.assertTrue(self.request(1720, 111, 10012)[4])
        self.request(1720, 111, 10012, rc=6)
        self.assertEqual(c.decode(self.request(1725, 111)[3][0])[4], [1500])
