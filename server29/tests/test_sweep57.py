from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import dispatch_jobs as jobs,presets_gm as gm
from game29 import CODEC as c
from unittest.mock import patch
import unittest
from save29 import Save

class Sweep57(unittest.TestCase):
    setup_context=Existing.setUp
    def setUp(self):
        self.setup_context()
        self.sv=self.ctx.save
        gm.apply_full_preset(self.sv)
        self.sv.data['stages']=[dict(id=r['stage'],progress=1,challenge_index_list=[0,1,2]) for r in jobs.SWEEPS.values()]
        self.sv.commit()
        self.team=b''.join(c.field(2,x['id']) for x in self.sv.data['avatars'][:3])
    def test_time_cost_and_once(self):
        with patch.object(jobs.time,'time',return_value=1800000000),patch('modules29.battle_stage.secrets.randbelow',side_effect=[0,2]):
            self.assertEqual(jobs.start(self.sv,c.field(1,1)+self.team,c,self.ctx.catalog)[2],0)
            self.assertEqual(jobs.start(self.sv,c.field(1,2)+self.team,c,self.ctx.catalog)[2],1)
            self.assertEqual(jobs.take(self.sv,c.field(1,1),c,self.ctx.catalog)[2],1)
            st=self.sv.reload()
            self.assertEqual(st['main']['stamina'],148)
            self.assertEqual(st['island']['story_sweeps'][0]['over_time'],1800000240)
            drops=st['island']['story_sweeps'][0]['drops']
            self.assertCountEqual([(d['is_stage_clear_drop'],d['num']) for d in drops
                                   if d['item_id']==10101],[(0,1),(1,1)])
            self.assertEqual(st['stages'][0]['enter_times'],1)
        with patch.object(jobs.time,'time',return_value=1800000241):
            sv=Save(self.path)
            self.assertEqual(c.decode(c.decode(jobs.info(sv,b'',c,{})[1])[2][0])[3],[1])
            self.assertEqual(jobs.take(sv,c.field(2,1),c,self.ctx.catalog)[2],0)
            st=sv.reload()
            self.assertEqual(next(a for a in st['avatars'] if a['id']==101)['fragment'],2)
            self.assertEqual(st['main']['scoin'],1001800)
            self.assertEqual(jobs.take(Save(self.path),c.field(1,1),c,self.ctx.catalog)[2],1)
            self.assertEqual(st,sv.reload())
    def test_combat_and_challenges(self):
        from modules29 import init_compat
        wire=c.decode(init_compat.config(self.sv,c,self.fail,self.ctx.catalog)[1])
        self.assertEqual([wire[i][0] for i in range(16,31)],list(init_compat.COMBAT_WEIGHTS))
        self.sv.data['stages'][0]['challenge_index_list']=[0,1]
        self.sv.commit()
        self.assertEqual(jobs.start(self.sv,c.field(1,1)+self.team,c,self.ctx.catalog)[2],1)
    def test_all_rows(self):
        self.assertEqual(len(jobs.SWEEPS),72)
        from copy import deepcopy
        base=deepcopy(self.sv.data)
        for sid,spec in jobs.SWEEPS.items():
            self.sv.data=deepcopy(base)
            self.sv.commit()
            self.assertEqual(jobs.start(self.sv,c.field(1,sid)+self.team,c,self.ctx.catalog)[2],0,sid)
            self.assertIn(spec['fragment'],self.ctx.catalog['stage_drop_display'][spec['stage']][0])
            self.assertEqual(jobs.duration({'dispatch_speed':60},spec['seconds']),spec['seconds']//60)
del Existing

