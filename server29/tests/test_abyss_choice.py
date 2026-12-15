import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_server29 import FIXTURES, SCRATCH
import game29 as c
from save29 import Save
from modules29 import endless as old, ow_endless as sea, router


class AbyssChoice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'save.json'
        self.clock = patch.object(old.time, 'time', return_value=1797243362)
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)
        state = json.loads((FIXTURES/'save_v29_lv80.json').read_bytes())
        a, _, _ = old._ensure_runtime(state)
        b, _, _ = sea._ensure_runtime(state)
        a.update(progress=25, max_progress=25, reward_progress=8, claimed_floors=list(range(1, 26)))
        b.update(score=51849, max_score=51849, reward_progress=18000)
        self.path.write_text(json.dumps(state), encoding='utf8')

    def modes(self):
        reply = old.status(Save(self.path), b'', c, None)
        return [c.decode(x)[1][0] for x in c.decode(reply[1])[2]]

    def enter(self, mode, preview=False):
        return old.enter(Save(self.path), mode, c, None, preview=preview)[2]

    def test_preview_and_lock(self):
        for m in (1, 2, 1, 2):
            self.assertEqual(self.enter(m, True), 0)
        self.assertEqual(self.modes(), [1, 2])
        self.assertEqual(self.enter(2), 0)
        self.assertEqual(self.modes(), [2])
        self.assertEqual(self.enter(1), 3)
        self.assertEqual(self.enter(2), 0)
        self.assertEqual(self.enter(1, True), 0)
        self.assertEqual(self.modes(), [2])
        for cmd in [141, 143, 147, 149, 219, 1201]:
            self.assertEqual(router.dispatch(cmd, Save(self.path), c.field(1, 1), c, None)[2], 1)

    def test_reservation_is_not_current(self):
        self.assertEqual(self.enter(1), 0)
        self.assertEqual(old.select_type(Save(self.path), c.field(1, 2), c, None)[2], 0)
        self.assertEqual(self.modes(), [1])
        self.assertEqual(self.enter(2), 3)
        for cmd, body in [(513, c.field(2, 3011)), (515, c.field(6, 301)), (1201, c.field(1, 2)), (1270, b''), (1282, b'')]:
            self.assertEqual(router.dispatch(cmd, Save(self.path), body, c, None)[2], 1)
        self.now.return_value = Save(self.path).reload()['endless_runtime']['end'] + 1
        self.assertEqual(self.modes(), [2])
        self.assertEqual(c.decode(old.last_reward(Save(self.path), b'', c, None)[1])[10], [1])
        self.now.return_value = Save(self.path).reload()['endless_runtime']['end'] + 1
        self.assertEqual(self.modes(), [1, 2])

    def test_reselect_preserves_both_ledgers_and_is_single_use(self):
        self.assertEqual(self.enter(1), 0)
        save = Save(self.path)
        def ledger():
            s = save.reload()
            a, b = s['endless_runtime'], s['ow_endless_runtime']
            return (a['progress'], a['max_progress'], a['claimed_floors'], a['reward_progress'],
                    b['score'], b['max_score'], b['reward_progress'], b['finish_monster_group_list'],
                    b['monster_group_progress'], s['materials'], s['main'])
        baseline = ledger()
        for target in (2, 1, 1):
            state = save.reload()
            begin = state['endless_runtime']['begin']
            old.gm_apply(state, 'endless_reselect', begin)
            save.commit()
            self.assertEqual(self.modes(), [1, 2])
            with self.assertRaises(ValueError):
                old.gm_apply(save.reload(), 'endless_reselect', begin)
            self.assertTrue(old.gm_describe(save.reload())['reselect_pending'])
            self.assertEqual(router.dispatch(1201, save, c.field(1, target), c, None)[2], 1)
            for m in (1, 2):
                self.assertEqual(self.enter(m, True), 0)
            self.assertEqual(self.modes(), [1, 2])
            self.assertEqual(self.enter(target), 0)
            self.assertEqual(self.modes(), [target])
            self.assertEqual(self.enter(3-target), 3)
            self.assertFalse(old.gm_describe(save.reload())['reselect_pending'])
            self.assertNotIn(4, c.decode(router.dispatch(1201, save, c.field(1, target), c, None)[1]))
            self.assertEqual(ledger(), baseline)

    def test_reselect_refuses_active_battle_and_stale_period(self):
        self.enter(1)
        save = Save(self.path)
        state = save.reload()
        begin = state['endless_runtime']['begin']
        with self.assertRaises(ValueError):
            old.gm_apply(state, 'endless_reselect', begin - 1)
        for section, key, value in [('endless_runtime','active',{'floor':3}),
                                     ('ow_endless_runtime','active_battle',{'battle_id':21}),
                                     ('ow_endless_runtime','stage_map',{'active_stage':{'map_id':301}})]:
            state = save.reload()
            state[section][key] = value
            with self.assertRaises(ValueError):
                old.gm_apply(state, 'endless_reselect', begin)
            self.assertEqual(state['endless_runtime']['current_mode'], 1)

    def test_two_boundaries_empty_period_and_pending_reselection(self):
        from datetime import datetime
        from modules29.local_modes import ZONE
        def at(day):
            return int(datetime(2026, 12, day, 4, tzinfo=ZONE).timestamp())

        def last():
            return c.decode(old.last_reward(Save(self.path), b'', c, None)[1])

        self.assertEqual(self.enter(2), 0)
        self.assertEqual(old.select_type(Save(self.path), c.field(1, 1), c, None)[2], 0)
        save = Save(self.path)
        state = save.reload()
        old.gm_apply(state, 'endless_reselect', at(14))
        save.commit()
        self.now.return_value = at(17) - 1
        self.assertEqual(self.modes(), [1, 2])
        before = save.reload()
        self.assertEqual(before['endless_runtime']['reward_progress'], 8)
        self.assertEqual(before['ow_endless_runtime']['reward_progress'], 18000)
        self.now.return_value += 1
        self.assertEqual(self.modes(), [1])
        self.assertEqual(last()[10], [2])
        self.assertEqual(last()[5], [51849])
        self.assertEqual(last()[2], [at(14)])
        s = save.reload()
        self.assertEqual(s['endless_runtime']['last_reward']['progress_or_score'], 25)
        for key in ('endless_runtime','ow_endless_runtime'):
            self.assertEqual(s[key]['begin'], at(17))
            self.assertEqual(s[key]['end'], at(21))
            self.assertEqual(s[key]['reward_progress'], 0)
        self.assertEqual(s['endless_runtime']['claimed_floors'], [])
        self.assertEqual(s['ow_endless_runtime']['finish_monster_group_list'], [])
        self.assertFalse(s['endless_runtime'].get('reselect_pending'))
        self.now.return_value = at(21) - 1
        self.assertEqual(self.modes(), [1])
        self.now.return_value += 1
        self.assertEqual(self.modes(), [1, 2])
        self.assertEqual(last(), {1:[0]}, 'Empty period must not return an older payout')
        self.assertEqual(last(), {1:[0]})
        self.assertEqual(before['materials'], [])
        self.assertEqual(save.reload()['materials'], [{'id': 9001, 'num': 15}])  # one Sea promotion

    def test_skip_reserved_period_and_no_stale_claim(self):
        self.assertEqual(self.enter(1), 0)
        old.select_type(Save(self.path), c.field(1, 2), c, None)
        self.now.return_value += 8 * 86400
        self.assertEqual(self.modes(), [1, 2])
        for mode in (1, 2):
            result = router.dispatch(1201, Save(self.path), c.field(1, mode), c, None)
            self.assertNotIn(4, c.decode(result[1]))
