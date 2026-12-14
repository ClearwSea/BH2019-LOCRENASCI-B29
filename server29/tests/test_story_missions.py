"""Regression coverage for the 2.9 story, from a fresh save through chapter 2."""
import hashlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from test_server29 import SCRATCH
import game29
from modules29 import battle_stage, missions_mail, story_missions


class StoryMissionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.path = root / 'account.json'
        self.save = game29.Save(self.path)
        self.catalog = game29.Context(root, self.path).catalog
        self.c = game29.CODEC

    def claim(self, mid):
        return missions_mail.mission_claim(self.save, self.c.field(1, mid), self.c, self.catalog)

    def snapshot(self):
        cmd, wire, rc = missions_mail.mission_data(self.save, b'', self.c, self.catalog)
        self.assertEqual((cmd, rc), (113, 0))
        fields = self.c.decode(wire)
        entries = [self.c.decode(item) for item in fields[2]]
        self.assertEqual(len(entries), len({row[1][0] for row in entries}))
        return {row[1][0]: (row[2][0], row[3][0]) for row in entries}, self.c.decode(fields[11][0])

    def complete_stage(self, sid):
        c = self.c
        cmd, begin, rc = battle_stage.begin(self.save, c.field(1, sid) + c.field(2, 101), c, self.catalog)
        self.assertEqual((cmd, rc), (44, 0), sid)
        key = c.decode(begin)[6][0]
        report = c.field(1, sid) + c.field(2, 1) + b''.join(c.field(6, i) for i in range(3))
        sign = hashlib.sha256(report + key + b'A0SL8WDU2DS').hexdigest()
        body = c.field(1, report) + c.field(2, sign)
        cmd, reply, rc = battle_stage.end(self.save, body, c, self.catalog)
        self.assertEqual((cmd, rc), (46, 0), sid)
        return body, reply

    def test_chapter_one_through_two_from_a_fresh_save(self):
        rows, step = self.snapshot()
        self.assertEqual(step, {1: [1], 2: [1]})
        self.assertEqual(rows[10001], (2, 0))
        self.assertNotIn(10002, rows)
        self.assertNotIn(10032, rows)
        self.assertEqual(self.claim(10001)[2], 3)
        self.assertEqual(self.claim(10002)[2], 3)

        for sid in range(10101, 10116):
            with self.subTest(stage=sid):
                self.complete_stage(sid)
                mid = sid - 100
                rows, _ = self.snapshot()
                self.assertEqual(rows[mid], (3, 1))
                self.assertEqual(self.claim(mid)[2], 0)
                self.assertEqual(self.claim(mid)[2], 3)
                if sid == 10108:
                    before = self.save.reload()['main']['skill_point']
                    cmd, wire, rc = self.claim(95301)
                    self.assertEqual((cmd, rc), (115, 0))
                    self.assertEqual(self.c.decode(self.c.decode(wire)[2][0])[5], [30])
                    self.assertEqual(self.save.reload()['main']['skill_point'], before + 30)
                    self.assertEqual(self.snapshot()[1], {1: [1], 2: [2], 3: [1]})
                    self.assertEqual(self.claim(95302)[2], 0)

        self.assertGreaterEqual(self.save.reload()['main']['level'], 7)
        self.assertEqual(self.snapshot()[0][10032], (2, 0))
        for sid, mid in ((10201, 10032), (10202, 10034), (10203, 10036)):
            body, response = self.complete_stage(sid)
            self.assertEqual(self.snapshot()[0][mid], (3, 1))
            self.assertEqual(self.claim(mid)[2], 0)
            original = self.path.read_bytes()
            self.assertEqual(battle_stage.end(self.save, body, self.c, self.catalog), (46, response, 0))
            self.assertEqual(self.path.read_bytes(), original)
        self.save = game29.Save(self.path)
        self.assertEqual(self.snapshot()[0][10036], (5, 1))
        self.assertEqual(self.snapshot()[0][10037], (2, 0))
        self.assertEqual(self.claim(10036)[2], 3)
        for _ in range(15):
            if self.save.reload()['main']['level'] >= 10:
                break
            self.complete_stage(10203)
        self.assertEqual(self.claim(95303)[2], 0)
        rows, step = self.snapshot()
        self.assertEqual(step, {1: [1], 2: [3], 3: [1, 2]})
        self.assertEqual(rows[95304], (3, 1))
        self.assertEqual(rows[95306], (3, 1))

    def test_atomic_capacity_failure_and_concurrent_retry(self):
        self.complete_stage(10101)
        state = self.save.reload()
        state['main']['equipment_size_limit'] = len(state['weapons']) + len(state['stigmata'])
        self.save.commit()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(result[2] for result in pool.map(self.claim, [10001, 10001])), [0, 3])
        self.assertEqual(self.save.reload()['mission_claims'], [10001])
        self.assertEqual(sum(item['id'] == 30004 for item in self.save.reload()['stigmata']), 0)

    def test_legacy_claims_and_expired_step_keep_earned_rewards(self):
        state = self.save.reload()
        state['main']['level'] = 20
        state['mission_claims'] = [10009, 95302]
        state['stages'] = [{'id': sid, 'progress': 1} for sid in (10107, 10112, 10115, 10201)]
        self.save.commit()
        rows, step = self.snapshot()
        self.assertEqual(rows[10009], (5, 1))
        self.assertEqual(rows[95302], (5, 1))
        self.assertNotIn(95307, rows)
        self.assertEqual(step[2], [1])
        self.assertEqual(rows[95301], (3, 5))
        self.assertNotIn(95313, rows)
        self.assertEqual(self.claim(95301)[2], 0)
        for mid in (95303, 95304, 95306):
            self.assertEqual(self.claim(mid)[2], 0)
        rows, step = self.snapshot()
        self.assertIn(4, step[3])
        self.assertEqual(rows[95313], (3, 1))
        self.assertEqual(self.claim(95313)[2], 0)
        self.assertEqual(self.claim(10009)[2], 3)

    def test_difficulty_and_supply_ui_gates_without_hidden_claims(self):
        state = self.save.reload()
        state['main']['level'] = 80
        state['stages'] = []
        self.save.commit()
        rows, _ = self.snapshot()
        self.assertFalse({10009, 11001, 12001} & rows.keys())
        state = self.save.reload()
        state['stages'] = [dict(id=i, progress=1) for i in (10109, 10206, 10212)]
        self.save.commit()
        rows, _ = self.snapshot()
        self.assertEqual([rows[k] for k in (10009, 10051, 11001)], [(3,1),(3,1),(2,0)])
        self.assertNotIn(12001, rows)
        state = self.save.reload()
        state['stages'].extend(dict(id=i, progress=1) for i in (20101,20220))
        self.save.commit()
        rows, _ = self.snapshot()
        self.assertEqual((rows[11001], rows[12001]), ((3,1),(2,0)))
        self.assertEqual(self.claim(10009)[2], 0)
        self.assertEqual(self.claim(10009)[2], 3)

    def test_catalog_items_and_event_bounds(self):
        self.assertEqual((len(story_missions.LINEAR), len(story_missions.STEPS), len(story_missions.ROWS)),
                         (41, 131, 309))
        for mid, row in story_missions.ROWS.items():
            with self.subTest(mission=mid):
                missions_mail.grant_reward(self.save.reload(), story_missions.reward_spec(row['reward']),
                                           self.catalog, self.c)
        state = self.save.reload()
        story_missions.record_event(state, 25, 201, 2)
        story_missions.record_event(state, 25, 201, 10)
        story_missions.record_event(state, 266, 2, 1)
        story_missions.record_event(state, 266, 999, 9)
        self.assertEqual(state['story_mission_events'], {'25:201': 10, '266:2': 1})

    def test_item_acquisition_survives_spending_the_fragment(self):
        state = self.save.reload()
        state['main']['level'] = 30
        missions_mail.grant_reward(state, {'items': [{'kind': 'avatar_fragment', 'id': 10102, 'count': 1}]},
                                   self.catalog, self.c)
        next(row for row in state['avatars'] if row['id'] == 102)['fragment'] = 0
        self.save.commit()
        self.save = game29.Save(self.path)
        self.assertEqual(story_missions.projection(self.save.reload())[0][95339], (3, 1))


if __name__ == '__main__':
    unittest.main()
