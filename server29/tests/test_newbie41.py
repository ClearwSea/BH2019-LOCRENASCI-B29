import sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import daily, newbie, router, init_compat


class NewbieTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'test.json'
        ctx = g.Context(self.path.parent, self.path)
        self.catalog = ctx.catalog
        self.save = ctx.save
        clock = patch.object(daily.time, 'time', return_value=1797249600)
        self.now = clock.start()
        self.addCleanup(clock.stop)

    def req(self, cmd, n=None, rc=0):
        self.assertNotIn(cmd, init_compat.COMMANDS)
        response, body, result = router.dispatch(cmd, g.Save(self.path), b'' if n is None else g.field(1,n), g.CODEC, self.catalog)
        self.assertEqual((response,result), (cmd+1,rc))
        return g.decode(body)

    def test_seven_logins_and_grants(self):
        self.req(336, rc=1)
        self.req(336, 2, 1)
        for day in range(1,8):
            newbie.touch_login(self.save)
            self.assertEqual(self.req(334)[2], [day])
            self.req(336, day)
            self.req(336, day, 1)
            self.now.return_value += 86400
        self.assertEqual(self.req(334)[3], list(range(1,8)))
        st = self.save.reload()
        self.assertEqual(next(a for a in st['avatars'] if a['id']==112)['star'],2)
        self.assertEqual(sum(x['level']==10 for x in st['weapons']+st['stigmata']),5)

    def test_gap_requires_new_streak_without_losing_claims(self):
        self.req(336, 1)
        self.now.return_value += 172800
        self.assertEqual(self.req(334)[2], [1])
        self.req(336, 1, 1)
        self.req(336, 2, 1)
        for day in range(2, 8):
            self.now.return_value += 86400
            self.req(336, day)
        self.assertTrue(any(a['id'] == 112 for a in self.save.reload()['avatars']))

    def test_level_and_deferred_gear(self):
        st = self.save.reload()
        st['main']['equipment_size_limit'] = 2
        self.save.commit()
        self.req(336,1)
        self.req(338,5,1)
        st=self.save.reload()
        self.assertEqual(st['signin_pending']['items'][0]['level'],10)
        st['main'].update(level=30,equipment_size_limit=3)
        self.save.commit()
        self.req(334)
        self.assertEqual(self.save.reload()['stigmata'][-1]['level'],10)
        self.assertNotIn('signin_pending',self.save.data)
        for lv in range(5,31,5):
            self.req(338,lv)
            self.req(338,lv,1)
        self.assertEqual(self.req(334)[4],list(range(5,31,5)))
        self.assertEqual(self.save.reload()['main']['skill_point'],15)
