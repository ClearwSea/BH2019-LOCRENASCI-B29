import unittest
from unittest.mock import patch
from test_venture58 import Venture58 as Base
from modules29 import home_full as h, resource_recovery as recovery, dispatch_jobs as jobs
from game29 import CODEC as c
from save29 import Save


class Cabin61(unittest.TestCase):
    setup_context = Base.setup_context
    setUp = Base.setUp
    call = Base.call

    def test_capacity_and_unlocks(self):
        s = self.sv.reload()
        isl = s['island']
        for level, cap in [(1,4),(5,6),(15,16),(34,16)]:
            isl['cabin_levels'] = {'5':level}
            self.assertEqual(len(h._ensure_ventures(s)), cap)
            self.assertEqual(len(h._ensure_ventures(s, refresh=True)), cap)
            self.assertNotIn(5, h._venture_rules(s)[2])
        isl['cabin_techs']={'5':[dict(pos_x=x,pos_y=y) for x,y in [(0,0),(1,0),(0,-1),(1,0)]]}
        slots,parallel,pool=h._venture_rules(s)
        self.assertEqual((slots,parallel),(18,2))
        self.assertIn(5,pool)
        self.assertIn(67,pool)
        self.assertNotIn(78,pool)
        s['main']['level']=79
        self.assertNotIn(67,h._venture_rules(s)[2])
        s['main']['level']=80
        isl['cabin_levels']['5']=33
        self.assertNotIn(67,h._venture_rules(s)[2])
        isl['cabin_levels']['5']=34
        isl['cabin_techs']['5']=[dict(pos_x=x,pos_y=y) for x,y in
            (map(int,k.split(':')) for k in h.VENTURE_CABIN['unlock'])]
        self.assertEqual(len(h._venture_rules(s)[2]),176)

    def test_old_jobs_and_refresh(self):
        with patch('time.time',return_value=1800000000) as clock:
            self.assertEqual(self.call(h.dispatch_island_venture,1,101),0)
            self.assertEqual(self.call(h.dispatch_island_venture,2,102),1)
            s=self.sv.reload()
            s['island'].update(cabin_levels={'5':6},cabin_techs={'5':[dict(pos_x=0,pos_y=-1)]})
            self.sv.commit()
            self.assertEqual(self.call(h.dispatch_island_venture,2,102),0)
            self.assertEqual(self.call(h.refresh_island_venture),0)
            s=self.sv.reload()
            s['island']['cabin_techs']={}
            s['island']['ventures'][0]['id']=78
            self.sv.commit()
            clock.return_value+=86400
            self.sv=Save(self.path)
            self.assertEqual(self.call(h.get_island_venture),0)
            self.assertEqual(self.sv.reload()['island']['venture_refresh_times'],0)
            self.assertEqual(jobs.occupied(self.sv.data),{101,102})
            self.assertEqual(self.call(h.get_island_venture_reward,0,1),0)
            self.assertFalse(jobs.occupied(self.sv.reload()))
            self.assertNotIn(78,[r['id'] for r in h._ensure_ventures(self.sv.data)])

    def test_receipts(self):
        m=dict(level=79,exp=recovery.PLAYER_LEVELS[79]['exp']-1)
        self.assertEqual(recovery.grant_captain_exp(m,1005,earned=True),1001)
        self.assertEqual(recovery.grant_captain_exp(m,30,earned=True),0)
        s=self.sv.reload()
        s['main']['exp']=995
        self.sv.commit()
        self.assertEqual(self.call(h.dispatch_island_venture,1,101),0)
        self.assertEqual(self.call(h.speed_up_island_venture,6011,1,1),0)
        reply=h.get_island_venture_reward(self.sv,c.field(1,1),c,self.ctx.catalog)
        self.assertEqual(c.decode(c.decode(reply[1])[2][0])[1],[5])
del Base
