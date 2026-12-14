import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from game29 import CODEC as c
from save29 import Save
from modules29 import chronicle_missions as cm, init_compat, presets_gm, router


class Chronicles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'account.json'
        shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', self.path)
        self.catalog = json.loads((ROOT / 'fixtures/p1_catalog.json').read_bytes())

    def call(self, cmd, *args, rc=0):
        body = b''.join(c.field(i, val) for i, val in enumerate(args, 1))
        if cmd in (117, 447):
            result = init_compat.dispatch(cmd, Save(self.path), body, c, lambda _: None, self.catalog)
        else:
            result = router.dispatch(cmd, Save(self.path), body, c, self.catalog)
        code, wire, status = result
        fields = c.decode(wire)
        self.assertEqual((code, fields[1], status), (cmd + 1, [rc], rc))
        return fields

    def test_warehouse_without_armada(self):
        before = self.path.read_bytes()
        self.assertEqual(self.call(447, rc=2), {1: [2]})
        self.call(447, 1, rc=1)
        self.assertEqual(before, self.path.read_bytes())

    def test_wiki_cg_snapshot_repeated_and_unsupported(self):
        self.call(117, 276, 0, b'', 127, 0)
        before = self.path.read_bytes()
        self.call(117, 276, 0, b'', 127, 0)
        self.call(117, 123, 0, b'', 1, 0, rc=2)
        self.call(117, 276, 0, b'', 3, 1, rc=1)
        self.assertEqual(before, self.path.read_bytes())
        self.assertEqual(Save(self.path).data['wiki_cg_count'], 127)

    def test_area_stars_claim_and_cold_read(self):
        save = Save(self.path)
        self.assertEqual(len(cm.progress(save.data)), 97)
        ids = cm.ROWS[62001]['stages']
        for sid, stars in zip(ids, [[0, 0, 1, 2, 3], []]):
            save.data['stages'].append(dict(id=sid, progress=1, challenge_index_list=stars))
        save.commit()
        self.assertEqual(cm.progress(save.data)[62001], 3)
        self.call(114, 62001, rc=3)
        save.data['stages'][-1]['challenge_index_list'] = [1]
        save.commit()
        coins = save.data['main']['scoin']
        self.assertEqual(cm.progress(save.data)[62004], 0)
        self.call(114, 62001)
        self.call(114, 62001, rc=3)
        state = Save(self.path).data
        self.assertEqual(state['main']['scoin'], coins + 8000)
        self.assertEqual(state['mission_claims'].count(62001), 1)
        rows = {r[1][0]: r for r in map(c.decode, self.call(112)[2])}
        self.assertEqual(rows[62001][2], [5])
        self.assertEqual(rows[62002][3], [4])

    def test_win_fields_and_team_tag(self):
        state = Save(self.path).data
        for fields in ({}, {15: [6]}, {15: [0, 0]}):
            cm.record_win(state, 214701, [101], fields)
        self.assertEqual(cm.progress(state)[66001], 0)
        cm.record_win(state, 214701, [101], {15: [5]})
        self.assertEqual(cm.progress(state)[66001], 1)
        self.assertEqual(cm.progress(state)[66010], 4)
        cm.record_win(state, 214821, [101], {12: [350]})
        cm.record_win(state, 214821, [301, 302], {12: [700]})
        self.assertEqual(cm.progress(state)[66081], 1)
        self.assertEqual(cm.progress(state)[66082], 1050)

    def test_no_early_reward_and_no_replay_across_both_commands(self):
        for first in (237, 907):
            shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', self.path)
            self.call(237, 110001, rc=3)
            self.call(907, 102, 1, rc=5)
            save = Save(self.path)
            for i in range(30):
                cm.record_win(save.data, 214701 + i % 8, [101], {15: [0]})
            save.commit()
            coins = save.data['main']['hcoin']
            if first == 237:
                self.call(237, 110001)
            else:
                self.call(907, 102, 1)
            before = self.path.read_bytes()
            self.call(907, 102, 1, rc=6)
            self.call(237, 110001, rc=4)
            self.assertEqual(before, self.path.read_bytes())
            self.assertEqual(c.decode(self.call(235, 102)[2][0])[2], [1])
            self.assertEqual(Save(self.path).data['main']['hcoin'], coins + 150)

    def test_duplicate_difficulty_preserves_clear(self):
        self.call(604, 102, 1)
        save = Save(self.path)
        save.data['stages'].append(dict(id=214701, progress=1))
        save.commit()
        before = self.path.read_bytes()
        self.call(604, 102, 1)
        self.call(604, 102, 2, rc=5)
        self.call(604, 102, rc=1)
        self.call(604, 102, 0, rc=4)
        self.call(235, 999, rc=2)
        self.assertEqual(before, self.path.read_bytes())
