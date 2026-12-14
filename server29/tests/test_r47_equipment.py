import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_server29 import SCRATCH
import game29 as game
from modules29 import core_login, router
from save29 import Save


FIXTURES = Path(__file__).resolve().parents[1] / 'fixtures'
CATALOG = json.loads((FIXTURES / 'p1_catalog.json').read_bytes())
CATALOG['growth'] = json.loads((FIXTURES / 'growth_catalog.json').read_bytes())
field = game.field


def gear(identity, uid, level=1, **extra):
    return {'id': identity, 'unique_id': uid, 'level': level, 'exp': 0, **extra}


def item(kind, uid, amount):
    return field(1, kind) + field(2, uid) + field(3, amount)


def ingredient_list(*materials):
    return b''.join(field(1, item(1, mid, amount)) for mid, amount in materials)


def growth(kind, uid, *materials):
    return field(1, field(1, kind) + field(2, uid)) + field(2, ingredient_list(*materials))


def refine(kind, uid, *materials):
    return field(1, kind) + field(2, uid) + field(3, ingredient_list(*materials))


def disjoin(kind, *uids):
    return field(1, kind) + b''.join(field(2, uid) for uid in uids) + field(3, 1)


class R47EquipmentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(directory.cleanup)
        clock = patch('modules29.resource_recovery.clock', return_value=1_797_268_800)
        clock.start()
        self.addCleanup(clock.stop)
        self.save = Save(Path(directory.name) / 'save.json')

    def request(self, command, body, rc=0):
        response, payload, actual_rc = router.COMMANDS[command](self.save, body, game.CODEC, CATALOG)
        payload = game.decode(payload)
        self.assertEqual((response, payload[1], actual_rc), (command + 1, [rc], rc))
        return payload

    def reject(self, command, body, rc=1):
        before = self.save.path.read_bytes()
        self.request(command, body, rc)
        self.assertEqual(self.save.path.read_bytes(), before)

    def restart(self):
        self.save = Save(self.save.path)
        return self.save.data

    def test_overweight_evolution_rolls_back_then_fits_after_removal(self):
        state = self.save.data
        state['main']['scoin'] = 1000
        state['materials'] = [{'id': 4005, 'num': 1}]
        state['weapons'] = [gear(20001, 1, level=5, is_protected=True)]
        state['stigmata'] = [gear(30003, 2), gear(30056, 3), gear(30115, 4)]
        state['avatars'][0].update(weapon_unique_id=1, stigmata_unique_id_1=2,
                                   stigmata_unique_id_2=3, stigmata_unique_id_3=4)
        self.save.commit()

        request = growth(3, 1, (4005, 1))
        self.request(39, field(1, 101) + field(2, 1) + field(3, 1))
        self.reject(37, request)
        self.request(39, field(1, 101) + field(2, 2) + field(3, 0))
        self.request(37, request)
        state = self.restart()
        self.assertEqual(state['weapons'], [gear(20002, 1, is_protected=True)])
        self.assertEqual(state['avatars'][0]['weapon_unique_id'], 1)
        self.assertEqual(state['materials'], [{'id': 4005, 'num': 0}])
        self.assertEqual(state['main']['scoin'], 500)
        self.reject(39, field(1, 101) + field(2, 2) + field(3, 2), rc=6)

    def test_sale_at_coin_limit_rejects_and_exact_fill_succeeds(self):
        state = self.save.data
        state['main'].update(scoin=990, scoin_limit=1000)
        state['stigmata'].append(gear(30001, 3))
        self.save.commit()
        sale = field(1, field(1, item(4, 3, 1)))
        self.reject(33, sale)
        self.save.reload()['main']['scoin'] = 950
        self.save.commit()
        self.assertEqual(self.request(33, sale)[2], [50])
        state = self.restart()
        self.assertEqual(state['main']['scoin'], 1000)
        self.assertEqual([row['unique_id'] for row in state['stigmata']], [2])

    def test_power_up_rejects_non_exp_ingredients_without_consuming_valid_ones(self):
        state = self.save.data
        state['main']['scoin'] = 1000
        state['materials'] = [{'id': 3000, 'num': 1}, {'id': 4005, 'num': 2}]
        self.save.commit()
        self.reject(31, growth(3, 1, (3000, 1), (4005, 1)))
        self.request(31, growth(3, 1, (3000, 1)))
        state = self.restart()
        self.assertEqual(state['main']['scoin'], 800)
        self.assertEqual([row['num'] for row in state['materials']], [0, 2])
        self.assertEqual((state['weapons'][0]['level'], state['weapons'][0]['exp']), (5, 63))

    def test_batch_rejects_weapon_without_recycling_outputs(self):
        state = self.save.data
        state['main']['scoin'] = 1000
        state['weapons'].extend([gear(20001, 3), gear(20514, 4)])
        self.save.commit()
        self.reject(179, disjoin(3, 3, 4))
        self.assertEqual(self.request(179, disjoin(3, 3))[2], [3])
        self.assertEqual([row['unique_id'] for row in self.restart()['weapons']], [1, 4])

    def test_affix_recycling_combines_normal_and_affix_outputs_at_cap(self):
        state = self.save.data
        state['main']['scoin'] = 1200
        state['stigmata'].extend([
            gear(30007, 3, is_affix_identify=True, slot_num=1,
                 rune_list=[{'rune_id': 10201, 'strength_percent': 40}]),
            gear(30007, 4, is_affix_identify=True, slot_num=0),
        ])
        state['materials'] = [{'id': 8101, 'num': 9_999_940}]
        self.save.commit()
        recycle = disjoin(4, 3, 4)
        self.reject(179, recycle)
        self.save.reload()['materials'][0]['num'] -= 1
        self.save.commit()
        self.assertEqual(self.request(179, recycle)[2], [3, 4])
        state = self.restart()
        self.assertEqual(state['main']['scoin'], 200)
        self.assertEqual(state['materials'], [{'id': 8101, 'num': 9_999_999}])
        self.assertEqual([row['unique_id'] for row in state['stigmata']], [2])
        self.reject(179, recycle)

    def test_affix_open_refine_select_and_rejections_survive_restart(self):
        state = self.save.data
        state['main']['level'] = 20
        state['stigmata'].append(gear(30007, 3))
        state['materials'] = [{'id': 8101, 'num': 11}]
        self.save.commit()
        self.reject(193, refine(1, 3, (8101, 10)), rc=3)
        self.reject(193, refine(2, 3) + field(4, 9999))
        self.reject(193, refine(2, 3, (8101, 10)) + field(4, 3))
        self.request(193, refine(2, 3, (8101, 10)))
        self.reject(191, field(1, 3), rc=3)
        self.reject(193, refine(1, 3, (8101, 1), (8101, 1)), rc=8)
        self.request(193, refine(1, 3, (8101, 1)))
        self.reject(193, refine(1, 3, (8101, 1)), rc=5)

        state = self.restart()
        candidate = state['stigmata'][-1]['wait_select_rune_list']
        self.assertEqual(len(candidate), 1)
        wire = core_login.equipment_data(self.save, field(2, 3), game.CODEC)[1]
        self.assertIn(10, game.decode(game.decode(wire)[3][0]))
        self.request(195, field(1, 3) + field(2, 1))
        state = self.restart()
        self.assertEqual(state['stigmata'][-1]['rune_list'], candidate)
        self.assertEqual(state['stigmata'][-1]['wait_select_rune_list'], [])
        self.assertEqual(state['materials'], [{'id': 8101, 'num': 0}])
        self.reject(195, field(1, 3) + field(2, 1), rc=3)
        self.reject(193, refine(1, 3, (8101, 1)), rc=10)

    def test_wrong_special_id_rejected_then_correct_recipe_accepted(self):
        state = self.save.data
        state['main']['level'] = 20
        state['stigmata'].append(gear(30034, 3, is_affix_identify=True, slot_num=2,
                                      rune_list=[{'rune_id': 10201, 'strength_percent': 40},
                                                 {'rune_id': 50041, 'strength_percent': 30}]))
        state['materials'] = [{'id': 8601, 'num': 1}, {'id': 8102, 'num': 100}]
        self.save.commit()
        self.reject(193, refine(3, 3, (8601, 1), (8102, 100)) + field(4, 999))
        self.request(193, refine(3, 3, (8601, 1), (8102, 100)) + field(4, 3))
        state = self.restart()
        self.assertEqual([m['num'] for m in state['materials']], [0, 0])
        self.assertEqual(len(state['stigmata'][-1]['wait_select_rune_list']), 2)

    def test_malformed_growth_and_sale_return_protocol_failures(self):
        self.reject(31, field(1, 7) + field(2, ingredient_list((3000, 1))))
        self.reject(37, field(1, item(3, 1, 1)) + field(2, field(1, 7)))
        self.reject(33, field(1, field(1, 7)))
        self.reject(179, disjoin(3, 3) + field(3, 1))
