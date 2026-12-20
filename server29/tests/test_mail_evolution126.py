"""R124 device regressions, including pre-migration reads and cold restarts."""
from concurrent.futures import ThreadPoolExecutor
import unittest

import test_story_missions as legacy
from game29 import CODEC as c, Save, switch_mail_cache
from modules29 import core_login, missions_mail as mm, story_missions as sm



def key(i):
    return c.field(1, c.field(1, i) + c.field(2, 1))


class MailAndEvolution(unittest.TestCase):
    setUp = legacy.StoryMissionsTests.setUp
    claim = legacy.StoryMissionsTests.claim

    def take(self, request):
        return mm.mail_claim(self.save, request, c, self.catalog)

    def restart(self):
        self.save = Save(self.path)
        core_login.main_data(self.save, b'', c)
        return self.save.reload()

    def test_single_then_all_and_concurrent_replay(self):
        state = self.save.reload()
        before = state['main']['scoin']
        state['mail_list'] = [dict(id=i, type=1, claimed=False, reward={'scoin': i})
                              for i in range(1, 13)]
        self.save.commit()
        self.assertEqual(self.take(key(12))[2], 0)
        self.save = Save(self.path)
        batch = b''.join(key(i) for i in range(12, 0, -1))
        with ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(self.take, [batch, batch]), key=lambda r: r[2])
        self.assertEqual([r[2] for r in results], [0, 1])
        self.assertEqual([c.decode(k)[1][0] for k in c.decode(results[0][1])[2]], list(range(11, 0, -1)))
        self.assertEqual(self.restart()['main']['scoin'], before + 78)
        raw = self.path.read_bytes()
        self.assertEqual(self.take(batch)[2], 1)
        self.assertEqual(self.path.read_bytes(), raw)

    def test_mixed_batch_skips_expired_but_rejects_invalid_and_overflow_atomically(self):
        state = self.save.reload()
        state['main']['scoin'] = 99999999
        state['mail_list'] = [dict(id=i, type=1, claimed=i == 1, expire_time=int(i == 4),
                                   reward={'scoin': 1}) for i in range(1, 5)]
        self.save.commit()
        raw = self.path.read_bytes()
        for i in (2, 3, 5):
            self.assertEqual(self.take(key(1) + key(2) + key(i))[2], 1)
            self.assertEqual(self.path.read_bytes(), raw)
        self.assertEqual(self.take(key(4))[2], 1)
        _, payload, rc = self.take(key(1) + key(2) + key(4))
        self.assertEqual((rc, [c.decode(r)[1][0] for r in c.decode(payload)[2]]), (0, [2]))
        self.assertEqual(self.restart()['main']['scoin'], 100000000)

    def test_cache_switch_preserves_receipts_for_each_save(self):
        root = self.path.parent
        path = root / 'save' / 'account.json'
        external = root / 'files'
        active = external / 'mail_backup' / '1'
        active.mkdir(parents=True)
        receipt = active / 'receipt'
        receipt.write_bytes(b'unknown')
        switch_mail_cache(Save(path), external)
        self.assertFalse(receipt.exists())
        self.assertEqual((external / 'mail_archives/1/legacy/receipt').read_bytes(), b'unknown')
        saves = {}
        for name in (b'a', b'b'):
            if name == b'b':
                path.write_bytes(self.path.read_bytes())
            switch_mail_cache(Save(path), external)
            self.assertFalse(receipt.exists())
            active.mkdir(exist_ok=True)
            receipt.write_bytes(name)
            saves[name] = path.read_bytes()
        for name in (b'b', b'a', b'b'):
            path.write_bytes(saves[name])
            switch_mail_cache(Save(path), external)
            self.assertEqual(receipt.read_bytes(), name)

    def test_every_evolution_requirement_and_persistent_evidence(self):
        cases = {95355: (20168, 20169), 95410: (30125, 30126),
                 95440: (31331, 31333), 95463: (30028, 30029)}
        self.assertEqual({m for m, r in sm.ROWS.items() if r['way'] == 224}, set(cases))
        self.assertEqual(sm.AMBIGUOUS_EVOLUTIONS, set(cases) - {95440})
        state = self.save.reload()
        for mid, (base, required) in cases.items():
            for ident in range(base, base + 3):
                item = dict(id=ident, level=1, unique_id=999)
                self.assertEqual(sm._equipment_progress(sm.ROWS[mid], None, [item], {}),
                                 int(ident >= required), (mid, ident))
            inventory = state['weapons' if base < 30000 else 'stigmata']
            inventory.append(dict(id=required, level=1, unique_id=999))
            self.save.commit()
            inventory.pop()
        self.save.commit()
        self.assertTrue(set(cases) <= set(self.restart()['story_earned']))

    def test_sold_colt_requires_independent_legacy_proof(self):
        state = self.save.reload()
        state['story_earned'] = [95354, 95355]
        self.assertNotIn(95355, sm._history(state))
        state['mission_claims'] = [95356]
        self.save._write()
        for _ in range(2):
            self.assertIn(95355, self.restart()['story_earned'])

    def test_current_group_rejects_base_form_then_allows_one_claim(self):
        state = self.save.reload()
        state['main']['level'] = 25
        state['mission_claims'] = [m for m, group in sm.STEP_BY_MISSION.items() if group < 24]
        state['story_earned'] = [95355]
        state['weapons'].append(dict(id=20168, level=15, unique_id=900))
        self.save._write()
        for snapshot in (self.save.reload, self.restart):
            rows, active, _ = sm.visible(snapshot())
            self.assertEqual(active, [24])
            self.assertEqual(rows[95355], (2, 0))
            self.assertEqual(self.claim(95355)[2], 3)
        weapon = next(w for w in self.save.reload()['weapons'] if w['unique_id'] == 900)
        weapon.update(id=20169, level=1)
        self.save.commit()
        self.assertEqual(sm.visible(self.restart())[0][95355], (3, 1))
        self.assertEqual(self.claim(95355)[2], 0)
        self.assertEqual(sm.visible(self.restart())[0][95355], (5, 1))
        self.assertEqual(self.claim(95355)[2], 3)

    def test_legacy_early_credit_and_pending_mail_rechecked_before_claim(self):
        state = self.save.reload()
        state.pop('story_evolution_checked', None)
        state.update(story_earned=[95355, 95410, 95440, 95463], mission_claims=[95463],
                     mail_list=[dict(id=1, type=1, claimed=False, story_mid=95355, reward={'scoin': 2000})])
        state['weapons'].append(dict(id=20168, level=15, unique_id=900))
        state['stigmata'].append(dict(id=30126, level=1, unique_id=901))
        self.save._write()
        self.assertNotIn(2, c.decode(mm.mail_data(self.save, b'', c, self.catalog)[1]))
        self.assertEqual(self.take(key(1))[2], 1)
        state = self.restart()
        self.assertTrue(state['mail_list'][0]['void'])
        self.assertNotIn(95355, state['story_earned'])
        self.assertTrue({95410, 95440} <= set(state['story_earned']))
        self.assertIn(95463, state['mission_claims'])
        state['main']['level'] = 80
        state['mission_claims'] = [mid for mid in sm.STEP_BY_MISSION if mid != 95355]
        state['story_cursor'] = 132
        state['weapons'][-1]['id'] = 20169
        self.save.commit()
        rows = [r for r in self.restart()['mail_list'] if r.get('story_mid') == 95355]
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.take(key(1))[2], 1)
        self.assertEqual(self.take(key(1) + key(rows[-1]['id']))[2], 0)
        self.assertEqual(self.restart()['mission_claims'].count(95355), 1)
