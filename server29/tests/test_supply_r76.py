from collections import Counter
import json
import tempfile
import time
import unittest
from pathlib import Path

from test_server29 import FIXTURES, SCRATCH
import game29 as game
from modules29 import gm_supply, router, supply_rotation as rotation
from save29 import Save


TABS = {'3': (4, 0), '5': (6, 0), '7': (6, 1), '12': (15, 0)}
LIST_REQUEST = game.field(1, 1) + game.field(2, 100)


def draw_request(channel, count, nonce, crystal=0):
    return (game.field(1, int(channel)) + game.field(2, count)
            + game.field(3, crystal) + game.field(4, nonce))


def material_count(state, item):
    return sum(row['num'] for row in state['materials'] if row['id'] == item)


class SupplyRegression(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'supply.json'

    def seed(self, **overrides):
        state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
        state['main'].update(hcoin=20000, friends_point=2000, equipment_size_limit=2080)
        state['materials'] = [{'id': ticket, 'num': 12} for ticket in (1101, 1102, 1103)]
        state.update(gacha_random=424242, gacha_pity={'5': 99, '7': 49},
                     gacha_ten_pity={'3': 9, '12': 9})
        state.update(overrides)
        self.path.write_text(json.dumps(state), encoding='utf8')
        return Save(self.path)

    def dispatch(self, channel, save, request, expected=0):
        command, body, code = router.dispatch(channel, save, request, game.CODEC, {})
        self.assertEqual((command, code), (channel + 1, expected))
        result = game.decode(body)
        self.assertEqual(result[1], [expected])
        return result

    def verify_tab(self, view, channel, key, state):
        tag, slot = TABS[channel]
        tab = game.decode(view[tag][slot])
        common = game.decode(tab[1][0])
        theme = rotation.THEMES[key]
        pool = rotation.BASE[channel]
        self.assertEqual(view[8], [state['gacha_random']])
        self.assertEqual((tab[2], tab[3]), ([pool['cost']], [pool['ticket']]))
        self.assertEqual(common[2], [f'SpriteOutput/B29Supply/{key}'.encode()])
        if channel == '5':
            self.assertEqual(common[5], theme['ids'])
            self.assertIn(theme['name'], common[4][0].decode())
            self.assertEqual((tab[13], tab[14], tab[16]),
                             ([100], [state['gacha_pity']['5']], theme['ids'][:1]))
            self.assertEqual(common[15], [64])
        else:
            self.assertEqual([game.decode(row)[1][0] for row in common[6] + common[7]],
                             theme['ids'])
            if channel == '7':
                self.assertIn(theme['name'], common[3][0].decode())
                self.assertEqual(common[4], [b''])
                self.assertEqual((tab[13], tab[14], tab[21]),
                                 ([50], [state['gacha_pity']['7']], theme['ids']))
            else:
                self.assertIn(theme['name'], common[4][0].decode())
                self.assertEqual(tab[11], [10 - state['gacha_ten_pity'][channel]])

    def verify_draw(self, save, channel, key, count, crystal):
        old = save.reload()
        now = int(time.time())
        result = self.dispatch(58, save, draw_request(channel, count, old['gacha_random'], crystal))
        state = Save(self.path).reload()
        pool = rotation.configure(channel, key)
        rewards = {row['id']: row for row in pool['rewards']}
        self.assertNotEqual(old['gacha_random'], state['gacha_random'])
        self.assertEqual(result[4], [state['gacha_random']])
        self.assertEqual(state['gacha_counts'][channel] - old.get('gacha_counts', {}).get(channel, 0), count)
        self.assertEqual(state['main']['hcoin'], old['main']['hcoin'] - count * pool['cost'] * crystal)
        for ticket in (1101, 1102, 1103):
            charged = count if not crystal and ticket == pool['ticket'] else 0
            self.assertEqual(material_count(state, ticket), material_count(old, ticket) - charged)
        self.assertEqual(state['main']['friends_point'], old['main']['friends_point'])
        drops = [game.decode(row) for row in result[2]]
        self.assertEqual(len(drops), count)
        awarded = Counter()
        for roll, history in zip(drops, state['supply_history'][channel][-count:], strict=True):
            item = roll[1][0]
            self.assertIn(item, rewards)
            self.assertEqual((roll[2], roll[3], roll[6], roll[7], roll[8]),
                             ([1], [1], [1001], [1], [1]))
            stamp, theme, recorded_item, split, bonus = history
            self.assertLessEqual(now, stamp)
            self.assertLessEqual(stamp, int(time.time()))
            self.assertEqual((theme, recorded_item, split, bonus), (key, item, roll.get(4, [0])[0], 1001))
            awarded[item] += 1
        self.assertEqual(material_count(state, 1001) - material_count(old, 1001),
                         count + awarded[1001])
        for item, count_awarded in awarded.items():
            kind = rewards[item]['kind']
            if kind in ('weapon', 'stigmata'):
                inventory = 'weapons' if kind == 'weapon' else 'stigmata'
                old_count = sum(row['id'] == item for row in old[inventory])
                new_count = sum(row['id'] == item for row in state[inventory])
                self.assertEqual(new_count - old_count, count_awarded)
            elif kind == 'material' and item != 1001:
                self.assertEqual(material_count(state, item) - material_count(old, item), count_awarded)
        self.verify_tab(game.decode(result[5][0]), channel, key, state)
        self.assertEqual(game.decode(result[5][0]), self.dispatch(62, Save(self.path), LIST_REQUEST))
        return drops, state

    def test_every_rotated_theme_channel_draws_and_reloads(self):
        visited = Counter()
        for key, theme in rotation.THEMES.items():
            channels = ('5',) if key.startswith('E') else ('3', '7', '12')
            for channel in channels:
                with self.subTest(theme=key, channel=channel):
                    visited[channel] += 1
                    default = rotation.DEFAULT[channel]
                    initial = next(other for other in rotation.THEMES
                                   if other.startswith(key[0]) and other != key) if key == default else default
                    save = self.seed(supply_keys={channel: initial})
                    old = self.dispatch(62, save, LIST_REQUEST)[8][0]
                    snapshot = save.reload()
                    gm_supply.switch(snapshot, channel, key, 0, 'single')
                    save.commit()
                    reopened = Save(self.path)
                    before = self.path.read_bytes()
                    self.dispatch(58, reopened, draw_request(channel, 1, old), expected=1)
                    self.assertEqual(self.path.read_bytes(), before)
                    saved = reopened.reload()
                    self.assertEqual(gm_supply.status(saved)['revision'], 1)
                    self.verify_tab(self.dispatch(62, reopened, LIST_REQUEST), channel, key, saved)

                    one, state = self.verify_draw(reopened, channel, key, 1, 0)
                    item = one[0][1][0]
                    if channel == '5':
                        avatar = theme['ids'][0]
                        self.assertEqual(item, rotation.CARDS[avatar]['card'])
                        self.assertEqual(state['gacha_pity'][channel], 0)
                        record = next(row for row in state['avatars'] if row['id'] == avatar)
                        previous = next((row for row in saved['avatars'] if row['id'] == avatar), {})
                        self.assertGreaterEqual(record['star'], 3)
                        self.assertEqual(record.get('fragment', 0) - previous.get('fragment', 0),
                                         one[0].get(4, [0])[0])
                    elif channel == '7':
                        self.assertIn(item, theme['ids'])
                        self.assertEqual(state['gacha_pity'][channel], 0)
                        self.assertEqual(rotation.collected(state, rotation.configure(channel, key)), {item})
                    else:
                        self.assertIn(item, {row['id'] for row in rotation.configure(channel, key)['guarantee']})
                        self.assertEqual(state['gacha_ten_pity'][channel], 0)

                    ten, persisted = self.verify_draw(Save(self.path), channel, key, 10, 1)
                    guaranteed = {row['id'] for row in rotation.configure(channel, key)['guarantee']}
                    self.assertTrue(guaranteed.intersection(roll[1][0] for roll in ten))
                    self.assertEqual(persisted['gacha_counts'][channel], 11)
                    self.assertEqual(len(persisted['supply_history'][channel]), 11)
                    self.assertEqual(gm_supply.status(persisted)['supply'][channel]['key'], key)
        self.assertEqual(visited, {'3': 37, '5': 31, '7': 37, '12': 37})

    def test_rejected_draws_and_list_values_preserve_save(self):
        save = self.seed()
        before = self.path.read_bytes()
        field = game.field
        for title, request in (
            ('empty', b''), ('invalid channel', draw_request('4', 1, 424242)),
            ('invalid quantity', draw_request('5', 2, 424242)),
            ('invalid crystal flag', draw_request('5', 1, 424242, 2)),
            ('duplicate channel', draw_request('5', 1, 424242) + field(1, 5)),
            ('unknown field', draw_request('5', 1, 424242) + field(8, 1)),
            ('wrong wire type', field(1, '5') + field(2, 1) + field(4, 424242)),
            ('missing nonce', field(1, 5) + field(2, 1)),
            ('zero nonce', draw_request('5', 1, 0)),
            ('stale nonce', draw_request('5', 1, 424241)),
            ('friends paid with crystal', draw_request('1', 1, 424242, 1)),
        ):
            with self.subTest(input=title):
                self.dispatch(58, save, request, expected=1)
                self.assertEqual(self.path.read_bytes(), before)
        for request in (field(1, 2), field(2, 4), field(2, '5')):
            self.dispatch(62, save, request, expected=1)
            self.assertEqual(self.path.read_bytes(), before)

        state = save.reload()
        state['main'].update(hcoin=279, friends_point=199)
        state['materials'] = [{'id': 1103, 'num': 9}]
        save.commit()
        before = self.path.read_bytes()
        for channel, count, crystal in (('1', 1, 0), ('3', 1, 0), ('5', 1, 1), ('5', 10, 0)):
            self.dispatch(58, save, draw_request(channel, count, 424242, crystal), expected=1)
            self.assertEqual(self.path.read_bytes(), before)

        state = save.reload()
        state['main']['level'] = 1
        save.commit()
        before = self.path.read_bytes()
        self.dispatch(62, save, LIST_REQUEST, expected=1)
        self.dispatch(58, save, draw_request('5', 1, 424242), expected=1)
        self.assertEqual(self.path.read_bytes(), before)
