from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import dispatch_jobs as jobs,presets_gm as gm,home_full as h,battle_stage
from game29 import CODEC as c
from unittest.mock import patch
from save29 import Save
import unittest

class Venture58(unittest.TestCase):
    setup_context=Existing.setUp
    def setUp(self):
        self.setup_context()
        self.sv=self.ctx.save
        gm.apply_full_preset(self.sv)
        s=self.sv.data
        s['island']={'ventures':[{'id':1},{'id':2}]}
        s['materials']=[{'id':6011,'num':2}]
        s['main']['stamina']=160
        self.sv.commit()
    def call(self,fn,*values):
        wire=b''.join(c.field(i,v) for i,v in enumerate(values,1))
        return fn(self.sv,wire,c,self.ctx.catalog)[2]
    def test_cancel(self):
        start=h.dispatch_island_venture
        cancel=h.cancel_dispatch_island_venture
        with patch.object(h.time,'time',return_value=1800000000):
            self.assertEqual(self.call(start,1,101),0)
            self.assertEqual(self.sv.reload()['island']['ventures'][0]['end_time'],1800000720)
            self.assertEqual(self.call(start,1,102),1)
            self.assertFalse(jobs.team(self.sv.data,[101]))
            self.assertEqual(self.call(battle_stage.begin,10101,101),5)
            self.assertEqual(self.call(h.get_island_venture_reward,1),1)
            self.assertEqual(self.sv.reload()['main']['stamina'],130)
            self.assertEqual(self.call(h.refresh_island_venture),0)
            self.assertEqual(self.call(cancel,1),0)
            self.assertEqual(self.call(cancel,1),1)
            self.assertEqual(self.sv.reload()['main']['stamina'],160)
            self.assertTrue(jobs.team(self.sv.data,[101]))
    def test_take(self):
        self.assertEqual(self.call(h.dispatch_island_venture,1,101),0)
        self.assertEqual(self.call(h.speed_up_island_venture,6011,2,1),1)
        self.assertEqual(self.call(h.speed_up_island_venture,6011,1,1),0)
        self.sv=Save(self.path)
        self.assertEqual(self.call(h.cancel_dispatch_island_venture,1),1)
        self.assertEqual(self.call(h.get_island_venture_reward,0,1),0)
        self.assertEqual(self.call(h.get_island_venture_reward,1),1)
        s=self.sv.reload()
        self.assertEqual(s['main']['scoin'],1001875)
        self.assertEqual(sum(i['num'] for i in s['materials'] if i['id'] in (1001,4001)),1)
        self.assertEqual(s['materials'][0]['num'],1)
        self.assertNotIn(101,jobs.occupied(s))
    def test_tables(self):
        from itertools import combinations
        v=jobs.VENTURES['jobs']
        self.assertEqual(len(v),176)
        self.assertEqual(set(map(int,v)),set(r['id'] for r in h._venture_pool()))
        actors=[dict(a,star=5) for a in self.sv.data['avatars'] if a.get('star')]
        for key,spec in v.items():
            self.assertTrue(all(battle_stage._classify_item(i)=='material' for i in spec['pool']))
            self.assertTrue(any(jobs.eligible(t,spec) for t in combinations(actors,3)),(key,spec))
del Existing

