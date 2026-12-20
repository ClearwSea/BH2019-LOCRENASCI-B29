"""R120 offline world progression, across real save reloads and weekly reset."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_openworld import ROOT, game29
from modules29 import openworld as ow, router, story_missions, world_tech

c = game29.CODEC
F = c.field
MONDAY = int(datetime(2026, 12, 20, 20, tzinfo=timezone.utc).timestamp())


class WorldProgress(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = MONDAY - 60
        self.enterContext(patch('time.time', side_effect=lambda: self.now))
        self.path = Path(tmp.name) / 'save.json'
        self.path.write_bytes((ROOT / 'fixtures/save_v29_lv80.json').read_bytes())
        self.cat = json.loads((ROOT / 'fixtures/p1_catalog.json').read_bytes())
        self.save = game29.Save(self.path)
        self.call(1051)

    def call(self, cmd, body=b'', ok=True):
        op, wire, rc = router.dispatch(cmd, self.save, body, c, self.cat)
        self.assertEqual((op, rc == 0), (cmd + 1, ok), (cmd, rc))
        self.assertEqual(c.decode(wire)[1], [rc])
        return c.decode(wire)

    def restart(self):
        self.save = game29.Save(self.path)

    def hq(self):
        self.save.reload()['openworld']['finish_story_ids'].append(308)
        self.save.commit()
        self.call(1059, F(1, 2))

    def ms(self, mid=2):
        return self.save.reload()['openworld']['maps'][str(mid)]

    def pick(self):
        pool = self.call(527, F(1, 2))[2]
        qid = c.decode(pool[0])[2][0]
        return F(1, 2) + F(2, qid), ow.ow_catalog()['quests'][str(qid)]['stamina_cost']

    def test_story_receipts_and_gates(self):
        original = self.path.read_bytes()
        for cmd, body in [(503, F(1, 703)), (505, F(1, 101) + F(2, 1)),
                          (507, F(1, 703)), (541, F(1, 1)), (1059, F(1, 2)),
                          (527, F(1, 2)), (509, F(1, 50) + F(3, 2))]:
            self.call(cmd, body, False)
        self.assertEqual(self.path.read_bytes(), original)
        self.save.reload()['main']['level'] = 17
        self.save.commit()
        self.call(503, F(1, 101), False)
        self.save.reload()['main']['level'] = 50
        self.save.commit()
        for sid in (101, 102, 103):
            b = F(1, sid)
            self.call(503, b)
            self.call(507, b, False)
            self.call(505, b + F(2, 1))
            if sid == 103:
                self.call(507, b, False)
                self.call(505, b + F(2, 6), False)
                self.call(505, b + F(2, 5))
                self.call(505, b + F(2, 1))
            self.restart()
            self.call(507, b)
            saved = self.save.reload()
            self.assertNotIn(2, self.call(507, b))
            self.call(505, b + F(2, 1))
            self.assertEqual(self.save.reload(), saved)
        self.save.reload()['openworld']['finish_story_ids'].extend([111, 207])
        self.save.commit()
        self.call(541, F(1, 2), False)
        self.call(541, F(1, 1) + F(2, 2), False)
        self.call(541, F(1, 1))
        self.assertNotIn(2, self.call(541, F(1, 1)))
        self.call(541, F(1, 2))

    def test_stamina_retry_cancel_and_wrong_map(self):
        self.hq()
        self.call(529, F(1, 2) + F(2, 3101), False)
        req, cost = self.pick()
        for cmd in (529, 539, 533, 535):
            self.call(cmd, F(1, 2) + F(2, 1000), False)
            self.call(cmd, F(1, 3) + F(2, 1000), False)
        self.save.reload()['main']['stamina'] = cost - 1
        self.save.commit()
        self.call(529, req, False)
        self.assertFalse(self.ms()['active_quests'])
        self.save.reload()['main']['stamina'] = cost
        self.save.commit()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: self.call(529, req), range(2)))
        self.restart()
        self.assertEqual(self.save.reload()['main']['stamina'], 0)
        self.assertEqual(len(self.ms()['active_quests']), 1)
        self.call(533, req, False)
        self.call(535, req)
        self.call(535, req, False)
        self.assertEqual(self.save.reload()['main']['stamina'], cost)
        self.assertNotIn('266:2', self.save.data.get('story_mission_events', {}))

    def test_settlement_and_pending_week(self):
        self.hq()
        req, cost = self.pick()
        self.call(529, req)
        self.call(539, req)
        self.call(539, req)
        self.call(535, req, False)
        self.now = MONDAY
        self.restart()
        self.call(1053, F(1, 2))
        self.assertEqual(self.ms()['active_quests'][0]['status'], ow.QUEST_FINISH)
        raw = self.path.read_bytes()
        with patch.object(ow, '_grant_catalog_reward', side_effect=ValueError):
            self.call(533, req, False)
        self.assertEqual(self.path.read_bytes(), raw)
        self.call(533, req)
        self.restart()
        state = self.save.reload()
        self.assertEqual(state['story_mission_events']['266:2'], 1)
        ms = self.ms()
        self.assertEqual(ms['challenge_score'], 100)
        earned = sum(world_tech.LEVELS[i][0] for i in range(1, ms['tech_level'])) + ms['tech_exp']
        self.assertGreaterEqual(earned, ((cost + 4) // 5) * 500)
        self.assertNotIn(2, self.call(533, req))
        for cmd in (529, 535, 539):
            self.call(cmd, req, False)
        self.assertEqual(self.save.reload(), state)

    def test_old_exhausted_pool_rollover(self):
        self.hq()
        state = self.save.reload()
        world = state['openworld']
        world.pop('week_start')
        ms = world['maps']['2']
        ids = ow.ow_catalog()['quests_by_map']['2']
        ms.update(active_quests=[dict(id=i, status=3) for i in ids],
                  select_quests=[dict(id=ids[0])], refresh_left_times=0, challenge_score=37700)
        self.save.commit()
        self.assertNotIn(2, self.call(527, F(1, 2)))
        self.call(531, F(1, 2), False)
        self.assertEqual(self.call(1051)[4], [MONDAY])
        self.assertEqual(self.call(501)[8], [MONDAY])
        self.now = MONDAY
        self.assertEqual(self.call(1051)[4], [MONDAY + 604800])
        self.restart()
        self.assertFalse(self.ms()['active_quests'])
        self.assertEqual(self.ms()['challenge_score'], 0)
        self.assertEqual(self.call(531, F(1, 2))[3], [98])
        req, _ = self.pick()
        self.call(529, req)
        self.now += 604800
        self.call(1051)
        self.assertEqual(len(self.ms()['active_quests']), 1)
        self.assertEqual(self.ms()['refresh_left_times'], 99)
        self.call(539, req)
        self.call(533, req)
        self.now -= 604800
        self.call(1051)
        self.assertEqual(self.ms()['challenge_score'], 100)

    def test_defense_best_and_reset(self):
        for score in (10000, 100, 100, 100, 100):
            self.call(1625)
            self.call(1627, F(1, 1) + F(2, 1) + F(3, score))
        self.call(1625, ok=False)
        self.restart()
        self.now = MONDAY
        self.assertEqual(c.decode(self.call(1635)[2][0])[2], [5])
        state = self.save.reload()
        md = state['openworld']['mecha_defense']
        self.assertEqual((md['last_rating'], md['best_rating']), (5, 1))
        state['mission_claims'] = [r['id'] for g in story_missions.STEPS if g['id'] < 103
                                   for r in g['missions']]
        self.assertEqual(story_missions.projection(state)[0][95536], (3, 1))
        self.call(1625)
        self.call(1627, F(1, 1) + F(2, 1) + F(3, 5000))
        self.assertEqual(c.decode(self.call(1635)[2][0])[2], [4])

    def test_legacy_jobs_key_claim_and_wrong_map_cleanup(self):
        ms = self.ms(1)
        ms.pop('quest_schema')
        ms.update(quest_level=10, quest_star=3, active_quests=[
            dict(id=3101, status=1), dict(id=1000, status=1), dict(id=3001, status=2)])
        self.save.commit()
        stamina = self.save.reload()['main']['stamina']
        self.call(535, F(1, 1) + F(2, 1000))
        self.assertEqual(self.save.reload()['main']['stamina'], stamina)
        self.assertEqual([q['id'] for q in self.ms(1)['active_quests']], [3001])
        self.call(533, F(1, 1) + F(2, 3001))
        self.assertEqual(self.ms(1)['quest_level'], 11)
        self.now = MONDAY
        self.call(1051)
        self.restart()
        self.assertEqual(self.call(614, F(1, 1))[3], [10])
        self.call(614, F(1, 1), False)

    def test_slot_budget_and_last_refresh(self):
        self.hq()
        ms = self.ms()
        ms.update(refresh_left_times=1, active_quests=[
            dict(id=3101+i, status=1, position=i+1) for i in range(5)])
        self.save.commit()
        self.assertEqual(self.call(531, F(1, 2))[3], [0])
        self.call(531, F(1, 2), False)
        req, _ = self.pick()
        before = self.path.read_bytes()
        self.call(529, req, False)
        self.assertEqual(self.path.read_bytes(), before)

    def test_event_chips_are_not_credited_twice(self):
        self.hq()
        for eid, item in ((555, 3001), (556, 5402)):
            b = F(1, eid) + F(2, F(1, item) + F(3, 3)) + F(3, 2)
            self.call(509, b)
            self.restart()
            self.call(509, b, False)
            if item == 3001:
                self.assertEqual(self.ms()['tech_level'], 1)
        self.assertEqual(self.ms()['tech_exp'], 1000)
        self.now = MONDAY
        self.call(1051)
        self.call(509, b, False)
        self.assertEqual(self.ms()['tech_exp'], 1000)

