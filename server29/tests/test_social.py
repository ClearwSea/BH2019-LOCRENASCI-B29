import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import game29 as g
from modules29 import social, core_login, avatar_equip, missions_mail, presets_gm

SCRATCH = Path(__file__).resolve().parents[2] / 'build/bh3-2019-dyn-check/p7'
SCRATCH.mkdir(parents=True, exist_ok=True)


class Social(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.path = Path(self.tmp.name) / 'save.json'
        shutil.copyfile(ROOT / 'fixtures/save_v29.json', self.path)
        self.save = g.Save(self.path)
        self.catalog = json.loads((ROOT / 'fixtures/p1_catalog.json').read_text(encoding='utf8'))
        self.catalog['growth'] = json.loads((ROOT / 'fixtures/growth_catalog.json').read_text(encoding='utf8'))

    def tearDown(self):
        self.tmp.cleanup()

    def test_profile_and_team_persist(self):
        c = g.CODEC
        self.assertEqual(social.nickname(self.save, g.field(1, '舰长'), c, self.catalog)[2], 0)
        self.assertEqual(social.self_desc(self.save, g.field(1, '你好'), c, self.catalog)[2], 0)
        self.assertEqual(social.assistant_avatar(self.save, g.field(1, 101), c, self.catalog)[2], 0)
        before = self.path.read_bytes()
        self.assertNotEqual(social.nickname(self.save, g.field(1, 'x' * 9), c, self.catalog)[2], 0)
        self.assertNotEqual(social.assistant_avatar(self.save, g.field(1, 999), c, self.catalog)[2], 0)
        self.assertEqual(before, self.path.read_bytes())
        state = self.save.reload()
        state['avatars'].extend([{'id': 102, 'star': 1}, {'id': 103, 'star': 1}])
        self.save.commit()
        team = g.field(1, g.field(1, 3) + b''.join(g.field(2, i) for i in (101, 102, 103)))
        self.assertTrue(social.update_team(self.save, team, c, self.catalog))
        self.save = g.Save(self.path)
        main = g.decode(core_login.main_data(self.save, b'', c)[1])
        self.assertEqual(main[2], ['舰长'.encode()]); self.assertEqual(main[16], ['你好'.encode()]); self.assertEqual(main[19], [101])
        projected = next(row for row in map(g.decode, g.decode(core_login.teams(self.save, b'', c)[1])[2]) if row[1] == [3])
        self.assertEqual(projected, {1: [3], 2: [101, 102, 103]})
        custom = g.field(1, g.field(1, 1) + g.field(2, '队伍') + b''.join(g.field(3, i) for i in (101, 102, 103)))
        self.assertEqual(social.update_custom_team(self.save, custom, c, self.catalog)[2], 0)
        projected = g.decode(g.decode(core_login.teams(g.Save(self.path), b'', c)[1])[3][0])
        self.assertEqual(projected, {1: [1], 2: ['队伍'.encode()], 3: [101, 102, 103]})
        before = self.path.read_bytes()
        social.update_team(self.save, g.field(1, g.field(1, 3) + g.field(2, 999)), c, self.catalog)
        self.assertEqual(before, self.path.read_bytes())

    def test_fragment_unlock_and_failed_retry(self):
        s = self.save.reload()
        a = next(x for x in s['avatars'] if x['id'] == 101)
        a.update(star=0, fragment=10)
        s['main']['equipment_size_limit'] = len(s['weapons']) + len(s['stigmata'])
        self.save.commit()
        before = self.path.read_bytes()
        self.assertNotEqual(avatar_equip.star_up(self.save, g.field(1, 101), g.CODEC, self.catalog)[2], 0)
        self.assertEqual(before, self.path.read_bytes())

        self.save.reload()['main']['equipment_size_limit'] += 1
        self.save.commit()
        self.assertEqual(avatar_equip.star_up(self.save, g.field(1, 101), g.CODEC, self.catalog)[2], 0)
        a = next(x for x in g.Save(self.path).reload()['avatars'] if x['id'] == 101)
        self.assertEqual((a['star'], a['fragment']), (1, 0))
        before = self.path.read_bytes()
        self.assertNotEqual(avatar_equip.star_up(self.save, g.field(1, 101), g.CODEC, self.catalog)[2], 0)
        self.assertEqual(before, self.path.read_bytes())

    def test_gm_fragment_seed_unowned_and_native_unlock(self):
        presets_gm.grant(self.save, {'items':[{'kind':'avatar_fragment','id':10102,'count':30}]})
        a = next(a for a in g.Save(self.path).reload()['avatars'] if a['id']==102)
        self.assertEqual((a['star'],a['fragment']),(0,30))
        self.assertEqual(avatar_equip.star_up(self.save,g.field(1,102),g.CODEC,self.catalog)[2],0)
        state=g.Save(self.path).reload(); a=next(a for a in state['avatars'] if a['id']==102)
        self.assertEqual((a['star'],a['fragment']),(2,0))
        self.assertEqual(next(w['id'] for w in state['weapons'] if w['unique_id']==a['weapon_unique_id']),20001)
        before=self.path.read_bytes()
        with self.assertRaises(ValueError):
            presets_gm.grant(self.save, {'items':[{'kind':'avatar_fragment','id':999999,'count':1}]})
        self.assertEqual(before,self.path.read_bytes())

    def test_claimed_mail_hidden_but_retained(self):
        s = self.save.reload()
        s['mail_list'] = [dict(id=i, type=1, title='t', content='c', sender='s', time=1,
                               reward={'hcoin': 1}, claimed=claimed) for i, claimed in ((1, True), (2, False))]
        self.save.commit()
        data = g.decode(missions_mail.mail_data(self.save, b'', g.CODEC, self.catalog)[1])
        self.assertEqual([g.decode(x)[1][0] for x in data[2]], [2])
        self.assertEqual(len(g.Save(self.path).reload()['mail_list']), 2)

    def test_fragment_mail_claim_once(self):
        s = self.save.reload()
        before = next(a for a in s['avatars'] if a['id'] == 101).get('fragment', 0)
        s['mail_list'] = [dict(id=7, type=1, title='t', content='c', sender='s', time=1,
                               reward={'items': [{'kind': 'avatar_fragment', 'id': 10101, 'count': 4}]}, claimed=False)]
        self.save.commit()
        key = g.field(1, g.field(1, 7) + g.field(2, 1))
        self.assertEqual(missions_mail.mail_claim(self.save, key, g.CODEC, self.catalog)[2], 0)
        self.assertNotEqual(missions_mail.mail_claim(g.Save(self.path), key, g.CODEC, self.catalog)[2], 0)
        state = g.Save(self.path).reload()
        self.assertTrue(state['mail_list'][0]['claimed'])
        self.assertEqual(next(a for a in state['avatars'] if a['id'] == 101)['fragment'], before + 4)
        self.assertNotIn(2, g.decode(missions_mail.mail_data(self.save, b'', g.CODEC, self.catalog)[1]))


if __name__ == '__main__':
    unittest.main()
