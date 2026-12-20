"""B29 acquisition, inventory and progression contracts."""
from collections import Counter
from copy import deepcopy
from threading import RLock
import unittest

import game29
from modules29 import avatar_equip as gear, battle_stage, missions_mail, shop_supply
from test_growth import CAT, C, equipment
import test_story_missions as story

ROWS = CAT['growth']['records']
field = C.field


class Memory:
    """Exercise real mutations without serializing every row of the two equipment tables."""
    def __init__(self):
        self.lock = RLock()
        self.data = dict(main=dict(scoin=10000000), avatars=[], weapons=[], stigmata=[], materials=[])

    def reload(self):
        return self.data

    def commit(self):
        pass


def evolution(kind, parts):
    return field(1, field(1, kind) + field(2, 1)) + field(2, b''.join(
        field(1, field(1, k) + field(2, i) + field(3, n)) for k, i, n in parts))


class GrowthContracts(unittest.TestCase):
    def test_every_evolution_recipe(self):
        weapons = {r['ID'] for r in ROWS['WeaponData']}
        counts = Counter()
        for kind, key, table in [(3, 'weapons', 'WeaponData'), (4, 'stigmata', 'StigmataData')]:
            for row in ROWS[table]:
                if not row['evoID']:
                    continue
                with self.subTest(item=row['ID']):
                    save = Memory()
                    save.data[key].append(dict(id=row['ID'], level=row['maxLv'], unique_id=1))
                    recipe = Counter()
                    for spec in row['evoMaterial']:
                        mid, amount = map(int, spec.split(':'))
                        if mid and amount:
                            recipe[mid] += amount
                    parts = []
                    for mid, amount in recipe.items():
                        if mid in weapons:
                            for _ in range(amount):
                                uid = len(save.data['weapons']) + 1
                                save.data['weapons'].append(dict(id=mid, level=1, unique_id=uid))
                                parts.append((3, uid, 1))
                        else:
                            save.data['materials'].append(dict(id=mid, num=amount))
                            parts.append((1, mid, amount))
                    body = evolution(kind, parts)
                    self.assertEqual(gear.equipment_evo(save, body, C, CAT)[2], 0)
                    self.assertEqual(save.data[key], [dict(id=row['evoID'], unique_id=1, level=1, exp=0)])
                    self.assertFalse(any(i['num'] for i in save.data['materials']))
                    counts[kind] += 1
        self.assertEqual(counts, {3: 633, 4: 887})

    def test_sacrifice_rollback(self):
        for case in ('self', 'protected', 'worn', 'training', 'bound', 'wrong', 'duplicate', 'poor'):
            with self.subTest(case=case):
                save = Memory()
                s = save.data
                s['weapons'] = [dict(id=25001, unique_id=1, level=15),
                                dict(id=25002 if case == 'wrong' else 25001, unique_id=2,
                                     level=1, is_protected=case == 'protected')]
                if case == 'worn':
                    s['avatars'] = [dict(weapon_unique_id=2)]
                if case == 'training':
                    s['dormitory'] = dict(facility_work={'3': dict(id=2)})
                if case == 'bound':
                    area = dict(avatar_ids=[101], avatar_equipment={'101': [2, 0, 0, 0]})
                    s['extra_story_challenge_runtime'] = {'1': dict(areas={'1': area})}
                if case == 'poor':
                    s['main']['scoin'] = 0
                before = deepcopy(s)
                parts = [(3, 1 if case == 'self' else 2, 1)] * (2 if case == 'duplicate' else 1)
                self.assertEqual(gear.equipment_evo(save, evolution(3, parts), C, CAT)[2], 1)
                self.assertEqual(save.data, before)

    def test_all_fragment_unlocks_and_ranks(self):
        for row in ROWS['AvatarData']:
            aid = row['avatarID']
            with self.subTest(avatar=aid):
                save = Memory()
                costs = {r['star']: r['upgradeFragment'] for r in ROWS['AvatarStarData'] if r['avatarID'] == aid}
                base = row['baseAvatarID']
                rank = row['unlockStar']
                need = sum(costs[i] for i in range(rank))
                save.data['avatars'].append(dict(id=aid, star=0, fragment=need + 1))
                if base:
                    self.assertEqual(gear.star_up(save, field(1, aid), C, CAT)[2], 1)
                    save.data['avatars'].append(dict(id=base, star=1))
                for target in range(rank, max(costs) + 1):
                    if target > rank:
                        save.data['avatars'][0]['fragment'] += costs[target - 1]
                    self.assertEqual(gear.star_up(save, field(1, aid), C, CAT)[2], 0)
                    avatar = save.data['avatars'][0]
                    self.assertEqual((avatar['star'], avatar['fragment'], avatar['weapon_unique_id']), (target, 1, 1))
                    self.assertEqual([w['id'] for w in save.data['weapons']], [shop_supply.AVATARS[60000+aid]['weapon']])
                self.assertEqual(gear.star_up(save, field(1, aid), C, CAT)[2], 1)

    setUp = story.StoryMissionsTests.setUp
    complete_stage = story.StoryMissionsTests.complete_stage

    def test_chronicle_no_pickup_and_restart(self):
        self.save.data['main']['level'] = 30
        self.save.commit()
        self.complete_stage(10101)
        body, _ = self.complete_stage(214601)
        self.save = game29.Save(self.path)
        battle_stage.end(self.save, body, C, self.catalog)
        self.complete_stage(214601)
        actor = next(a for a in self.save.reload()['avatars'] if a['id'] == 501)
        self.assertEqual((actor['star'], actor['fragment']), (0, 1))
        self.assertEqual(battle_stage.begin(self.save, field(1, 10101)+field(2, 501), C, self.catalog)[2], 5)
        card = dict(items=[dict(kind='avatar_card', id=60501, count=1)])
        s = self.save.reload()
        missions_mail.grant_reward(s, card, self.catalog, C)
        missions_mail.grant_reward(s, card, self.catalog, C)
        self.save.commit()
        actor = next(a for a in game29.Save(self.path).data['avatars'] if a['id'] == 501)
        self.assertEqual(actor['fragment'], 1 + shop_supply.AVATARS[60501]['recount'][str(actor['star'])])
        self.assertEqual(battle_stage.begin(self.save, field(1, 10101)+field(2, 501), C, self.catalog)[2], 0)

    def test_first_clear_overflow_survives_restart_and_replay(self):
        from modules29 import core_login
        s = self.save.data
        s['main']['level'] = 30
        s['avatars'].append(dict(id=501, star=0, fragment=9999))
        self.save.commit()
        self.complete_stage(10101)
        body, _ = self.complete_stage(214601)
        self.save = game29.Save(self.path)
        battle_stage.end(self.save, body, C, self.catalog)
        s = self.save.reload()
        self.assertEqual(s['mission_pending']['items'], [dict(kind='avatar_fragment', id=10501, count=1)])
        self.assertEqual(s['stage_runtime']['settlements'][-1]['credited_drops'], [])
        self.assertEqual(gear.star_up(self.save, field(1,501), C, self.catalog)[2], 0)
        for _ in range(2):
            core_login.main_data(self.save, b'', C)
        s = game29.Save(self.path).data
        self.assertNotIn('mission_pending', s)
        self.assertEqual(next(a['fragment'] for a in s['avatars'] if a['id']==501), 9970)

    def test_caps_and_skill_materials(self):
        s = self.save.data
        s['main'].update(scoin=100000, skill_point=5)
        s['materials'] = [dict(id=1001, num=100), dict(id=3000, num=100), dict(id=2005, num=3)]
        self.save.commit()
        for fn, body in [(gear.grow_avatar, field(1,101)+field(2,1001)+field(3,100)),
                         (gear.equipment_power_up, equipment(3,1,3000,100))]:
            self.assertEqual(fn(self.save, body, C, CAT)[2], 0)
        self.assertTrue(all(0 < m['num'] < 100 for m in self.save.reload()['materials'][:2]))
        s = self.save.data
        s['main']['level'] = 50
        s['avatars'].append(dict(id=211, star=2, level=40, fragment=0, dorm_skill_point=5))
        self.save.commit()
        skill = field(1,211)+field(2,171)+field(3,1703)
        before = self.path.read_bytes()
        for fn, body in [(gear.skill_up, skill+field(4,2)), (gear.skill_up, skill+field(4,1)*2),
                         (gear.star_up,b''), (gear.grow_avatar,b'')]:
            self.assertEqual(fn(self.save,body,C,CAT)[2], 1)
            self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(gear.skill_up(self.save, skill+field(4,1), C, CAT)[2], 0)
        s = game29.Save(self.path).data
        actor = next(a for a in s['avatars'] if a['id']==211)
        self.assertEqual(actor['skill_list'][0]['sub_skill_list'][0]['level'], 2)
        self.assertEqual((actor.get('dorm_skill_point',0), s['main']['skill_point']), (0,0))
        self.assertEqual(next(m['num'] for m in s['materials'] if m['id']==2005), 0)

