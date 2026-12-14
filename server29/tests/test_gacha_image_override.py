import json
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import server29
from modules29.gacha_display import display


class ImageOverrideTests(unittest.TestCase):
    def test_opt_in_only_affects_requested_tab(self):
        pools = json.loads((Path(__file__).resolve().parent.parent / 'fixtures/gacha_pools.json').read_text(encoding='utf8'))
        state = {'main': {'level': 80}, 'gacha_random': 1, 'gacha_pity': {}}
        with patch.dict(os.environ, {'BH3_GACHA_IMAGE_3': 'event/gachapic/gachapicw1a'}, clear=True):
            decoded = server29.decode(display(state, server29.CODEC, 1, 100, pools))
        precision = server29.decode(server29.decode(decoded[4][0])[1][0])
        expansion = server29.decode(server29.decode(decoded[6][0])[1][0])
        self.assertEqual(precision[2][0], b'event/gachapic/gachapicw1a')
        self.assertEqual(expansion[2][0].decode(), pools['5']['image_fallback'])
        with patch.dict(os.environ, {}, clear=True), patch('modules29.gacha_display.dynamic_assets_enabled', return_value=True):
            decoded = server29.decode(display(state, server29.CODEC, 1, 100, pools))
        for tag, kind in ((4, '3'), (6, '5')):
            pool = server29.decode(server29.decode(decoded[tag][0])[1][0])
            self.assertEqual(pool[2][0].decode(), pools[kind]['image'])
