"""Cross-chapter loadouts, destructive equipment actions and dormant training jobs."""
from copy import deepcopy

from test_battle132 import CampaignCase, f, fields, report
from test_forge51 import prepare
from test_r47_equipment import gear, growth
from game29 import CODEC as c, decode
from modules29 import (battle_stage, core_login, editor_api29, extra_story, forge,
                       home_full, shop29)


def sale(kind, *uids):
    return f(1, b''.join(f(1, fields(kind, uid)) for uid in uids))


class Equipment132(CampaignCase):
    def lock(self, sid):
        extra_story.record_challenge_clear(self.save.data, battle_stage.stage_config(sid), [101])
        self.save.commit()

    def protected(self, kind, uid, reason):
        before = self.path.read_bytes()
        self.send(33, sale(kind, uid), 1)
        self.send(179, fields(kind, uid), 1)
        with self.assertRaises(forge.Reject) as raised:
            forge.ingredients(deepcopy(self.save.reload()), f(1, fields(kind, uid)), c)
        self.assertEqual(raised.exception.args[0], reason)
        api = editor_api29.EditorAPI(self.save, self.catalog, {}, {})
        with self.assertRaises(ValueError):
            api._apply(self.save.data, dict(op='equipment_delete', uid=uid))
        self.assertEqual(self.path.read_bytes(), before)

    def test_cross_chapter_different_weapons_do_not_block_unrelated_operations(self):
        state = self.save.reload()
        state['weapons'].extend([gear(20001, 50), gear(20001, 51)])
        state['stages'].extend([dict(id=sid, progress=1) for sid in (214613, 214646)])
        self.save.commit()
        for cid, sid in ((102, 214701), (104, 214721)):
            if cid == 104:
                self.send(39, fields(101, 1, 3))
            self.send(604, fields(cid, 1))
            self.send(45, report(self.begin(sid)))
        self.assertEqual(extra_story.bound_equipment_ids(self.restart()), {1, 2, 3})
        self.send(33, sale(3, 50))
        self.send(179, fields(3, 51))
        state = self.save.reload()
        level = state['main']['level']
        req = prepare(state, forge.RECIPES[12619])
        state['main']['level'] = level
        self.save.commit()
        self.send(1957, req)
        self.assertEqual(decode(self.send(909, fields(101))[2][0])[2], [3])
        self.assertEqual(self.send(1101)[2], [0])
        self.send(1103, fields(1))
        self.send(1103, fields(0))
        # Pre-R132 has no chapter preference and keeps both original snapshots.
        state = self.save.reload()
        state['extra_story_state'].pop('last_challenge_chapter')
        self.save.commit()
        self.restart()
        self.assertEqual(decode(self.send(909, fields(101))[2][0])[2], [3])
        self.protected(3, 1, 5)
        self.send(604, fields(104, 0))
        self.assertEqual(decode(self.send(909, fields(101))[2][0])[2], [1])
        self.send(1103, fields(1))
        self.assertEqual(self.restart()['avatars'][0]['weapon_unique_id'], 1)
        self.protected(3, 3, 5)
        self.send(604, fields(102, 0))
        self.protected(3, 3, 5)
        self.send(1103, fields(0))
        self.assertEqual(self.restart()['avatars'][0]['weapon_unique_id'], 3)
        self.assertFalse(extra_story.bound_equipment_ids(self.save.data))
        self.send(33, sale(3, 1))

    def test_repeated_clear_preserves_all_locks_even_without_owner_map(self):
        self.save.data['weapons'].extend([gear(20001, 50), gear(20001, 51)])
        self.lock(214701)
        self.send(39, fields(101, 1, 3))
        self.lock(214702)
        self.send(39, fields(101, 1, 50))
        self.protected(3, 3, 5)
        self.protected(3, 1, 5)
        area = self.save.data['extra_story_challenge_runtime']['102']['areas']['2405']
        area.pop('avatar_equipment')
        self.save.commit()
        self.protected(3, 3, 5)
        self.send(909, fields(101), 1)
        self.send(33, sale(3, 51))
        self.assertEqual(extra_story.bound_equipment_ids(self.restart()), {1, 2, 3})

    def test_grand_keys_and_pending_runes_cannot_be_consumed(self):
        keys = home_full.GRANDKEY_CATALOG['weapon_to_main']
        self.assertEqual(len(keys), 33)
        state = self.save.data
        for uid, wid in enumerate(keys, 10):
            state['weapons'].append(gear(int(wid), uid))
        state['weapons'].append(gear(20001, 50))
        state['stigmata'].append(gear(30001, 51, wait_select_rune_list=[
            dict(rune_id=30111, strength_percent=80)]))
        self.save.commit()
        for uid, wid in enumerate(keys, 10):
            with self.subTest(weapon=wid):
                self.protected(3, uid, 11)
        self.protected(4, 51, 7)
        before = self.path.read_bytes()
        self.send(33, sale(3, 50, 10), 1)
        self.send(179, fields(3, 50) + f(2, 10), 1)
        self.assertEqual(self.path.read_bytes(), before)

    def test_sold_affixes_never_follow_the_next_stigmata_with_recycled_uid(self):
        state = self.save.data
        state['stigmata'].append(gear(30001, 4))
        state['stigmata_affixes'] = {'4': dict(slot_num=1), '5': dict(slot_num=2)}
        self.save.commit()
        self.send(33, sale(4, 4))
        state = self.restart()
        self.assertEqual(state['stigmata_affixes'], {})
        self.assertNotIn(4, [r['unique_id'] for r in state['stigmata']])
        shop29._grant_equipment(state, 'stigmata', 30001, 1, 1)
        self.assertEqual(state['stigmata'][-1]['unique_id'], 4)
        self.save.commit()
        def affix_materials():
            return sum(i['num'] for i in self.save.reload()['materials'] if i['id'] == 8101)
        before = affix_materials()
        self.send(179, fields(4, 4))
        self.assertEqual(affix_materials(), before)

    def test_evolving_reserve_must_fit_its_saved_slots_then_can_grow(self):
        state = self.save.data
        state['materials'] = [dict(id=4005, num=1), dict(id=3000, num=1)]
        state['weapons'] = [gear(20001, 1, level=5), gear(20001, 5)]
        state['stigmata'] = [gear(30003, 2), gear(30056, 3), gear(30115, 4)]
        state['avatars'][0].update(weapon_unique_id=1, stigmata_unique_id_1=2,
                                   stigmata_unique_id_2=3, stigmata_unique_id_3=4)
        self.lock(214701)
        self.send(39, fields(101, 1, 5))
        self.send(39, fields(101, 2, 0))
        request = growth(3, 1, (4005, 1))
        before = self.path.read_bytes()
        self.send(37, request, 1)
        self.assertEqual(self.path.read_bytes(), before)
        state = self.save.reload()
        state['avatars'][0]['level'] = 80
        self.save.commit()
        self.send(37, request)
        self.send(31, growth(3, 1, (3000, 1)))
        self.send(1103, fields(1))
        state = self.restart()
        self.assertEqual(state['avatars'][0]['weapon_unique_id'], 1)
        self.assertEqual(state['weapons'][0]['id'], 20002)
        self.assertGreater(state['weapons'][0]['level'] + state['weapons'][0]['exp'], 1)
        self.send(1103, fields(0))
        self.assertEqual(self.restart()['avatars'][0]['weapon_unique_id'], 5)

    def test_capped_training_and_batch_failure_preserve_power(self):
        state = self.save.data
        state['dormitory'] = dict(power=55, facility_levels={'7': 3})
        state['avatars'][0].update(dorm_skill_point=50, level=80, exp=45860)
        self.save.commit()
        before = self.path.read_bytes()
        for kind in (1, 2):
            self.send(727, fields(kind, 101), 5)
        batch = f(1, fields(3, None, 3)) + f(1, fields(2, None, 101))
        self.send(727, batch, 5)
        self.assertEqual(self.path.read_bytes(), before)
        self.send(727, fields(3, 3))
        self.assertEqual(self.restart()['dormitory']['power'], 45)
        self.protected(3, 3, 12)
        api = editor_api29.EditorAPI(self.save, self.catalog, {}, {})
        with self.assertRaises(ValueError):
            api._apply(self.save.data, dict(op='equipment_edit', uid=3, level=2))
        self.send(731, fields(3))
        self.assertEqual(self.restart()['dormitory']['power'], 55)

    def test_orphan_training_releases_once_and_never_rewards_a_reused_uid(self):
        for operation in ('cancel', 'main', 'dorm'):
            with self.subTest(operation=operation):
                state = self.save.reload()
                state['dormitory'] = dict(power=30, facility_levels={'7': 3}, starter_seeded=True,
                                          facility_work={'3': dict(id=999, begin_time=1, energy_spent=7),
                                                         '4': dict(id=998, begin_time=1)})
                self.save.commit()
                self.restart()
                if operation == 'cancel':
                    self.send(731, fields(3))
                    self.send(731, fields(4))
                elif operation == 'dorm':
                    self.send(701, fields(2))
                else:
                    core_login.main_data(self.save, b'', c)
                dorm = self.restart()['dormitory']
                self.assertEqual((dorm['power'], dorm['facility_work']), (37, {}))
                self.send(731, fields(3), 2)
                self.send(729, fields(3), 3)
                core_login.main_data(self.save, b'', c)
                self.assertEqual(self.restart()['dormitory']['power'], 37)
                self.send(727, fields(3, 3))
                self.send(731, fields(3))
                self.assertEqual(self.restart()['dormitory']['power'], 37)

    def test_challenge_binds_entry_loadout_and_releases_on_defeat(self):
        self.save.data['stages'].append(dict(id=214613, progress=1))
        self.save.commit()
        self.send(604, fields(102, 1))
        start = self.begin(214701)
        self.send(39, fields(101, 1, 3))
        self.protected(3, 1, 5)
        self.send(45, report(start, status=2))
        self.assertFalse(extra_story.bound_equipment_ids(self.restart()))
        start = self.begin(214701)
        self.send(39, fields(101, 1, 1))
        self.protected(3, 3, 5)
        self.restart()
        self.send(45, report(start))
        self.assertEqual(decode(self.send(909, fields(101))[2][0])[2], [3])
        self.assertEqual(extra_story.bound_equipment_ids(self.restart()), {2, 3})

    def test_old_sale_keeps_current_weapon_on_exit_and_restores_the_other_slots(self):
        self.lock(214701)
        self.send(39, fields(101, 1, 3))
        self.send(39, fields(101, 2, 0))
        self.send(1103, fields(1))
        state = self.save.reload()
        state['weapons'] = [w for w in state['weapons'] if w['unique_id'] != 3]
        self.save.commit()
        before = self.restart()
        self.send(1103, fields(0))
        after = self.restart()
        self.assertEqual(after['extra_story_state']['bind_equip_mode'], 0)
        self.assertEqual(after['avatars'][0]['weapon_unique_id'], 1)
        self.assertEqual(after['avatars'][0]['stigmata_unique_id_1'], 0)
        self.assertEqual(after['weapons'], before['weapons'])
        self.assertEqual(after['main'], before['main'])
        self.assertEqual(self.send(1103, fields(0))[2], [0])
