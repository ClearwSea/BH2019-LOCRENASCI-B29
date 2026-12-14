import json
import unittest
from pathlib import Path

import server29 as s
from modules29.gacha_display import display


class GachaDisplayTests(unittest.TestCase):
    def test_four_tabs_and_pity(self):
        pools = json.loads((Path(__file__).resolve().parents[1] / 'fixtures/gacha_pools.json').read_text(encoding='utf8'))
        state = {'main': {'level':80}, 'gacha_random':17, 'gacha_pity': {'3':3, '5':42, '7':12, '12':4}}
        result = s.decode(display(state, s.CODEC, 1, 100, pools))
        self.assertEqual(set(result), {1,2,3,4,6,8,10,11,12,15})
        precision = s.decode(result[4][0]); precision_b = s.decode(result[15][0])
        std_equip = s.decode(result[10][0])
        self.assertEqual(len(result[6]), 2)
        expansion = s.decode(result[6][0]); expansion_equip = s.decode(result[6][1])
        precision_common = s.decode(precision[1][0]); precision_b_common = s.decode(precision_b[1][0])
        expansion_common = s.decode(expansion[1][0]); expansion_equip_common = s.decode(expansion_equip[1][0])
        self.assertEqual((precision[2], precision[3], precision[11]), ([280], [1102], [7]))
        self.assertEqual((precision_b[2], precision_b[3], precision_b[11]), ([280], [1102], [6]))
        self.assertEqual((std_equip[2], std_equip[3]), ([280], [1101]))
        self.assertEqual((expansion[3], expansion[9], expansion[13], expansion[14]), ([1103], [5], [100], [42]))
        self.assertEqual((expansion_equip[3], expansion_equip[9], expansion_equip[13], expansion_equip[14]), ([1102], [7], [50], [12]))
        self.assertEqual(expansion_common[5], [704, 203])
        self.assertEqual(expansion_common[15], [64])
        self.assertEqual(expansion_equip_common[15], [66])
        self.assertEqual(expansion[15], [1])
        self.assertEqual(expansion[16], [704])
        self.assertEqual(expansion_equip[15], [2])
        self.assertEqual(expansion_equip[21], [20951, 31891, 31901, 31911])
        self.assertNotIn(17, expansion)
        self.assertIn('剩余 7 次', precision_common[4][0].decode('utf8'))
        self.assertIn('剩余 6 次', precision_b_common[4][0].decode('utf8'))
        self.assertEqual([s.decode(v)[1][0] for v in precision_common[6]], [20951])
        self.assertEqual([s.decode(v)[1][0] for v in precision_common[7]], [31891,31901,31911])
        self.assertEqual([s.decode(v)[1][0] for v in precision_b_common[6]], [20153])
        self.assertEqual([s.decode(v)[1][0] for v in precision_b_common[7]], [30299,30303,30307])
        self.assertLess(precision[5][0], precision[4][0])
        self.assertLess(expansion[8][0], expansion[7][0])


if __name__ == '__main__':
    unittest.main()
