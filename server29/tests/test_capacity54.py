import unittest
from copy import deepcopy
from test_main_story_drops import MainStoryDropTests as _Existing
from modules29 import presets_gm, resource_recovery as rr, missions_mail
from game29 import CODEC as c

class Capacity54(unittest.TestCase):
    setUp = _Existing.setUp
    begin = _Existing.begin
    end = _Existing.end
    end_request = _Existing.end_request

    def test_full_victory_receipt_and_restart(self):
        sv = self.ctx.save
        unlocked = sv.reload()['stages']
        presets_gm.apply_full_preset(sv)
        st = sv.reload()
        st['stages'] = unlocked
        st['main'].update(scoin=99999999, exp=1000)
        next(x for x in st['materials'] if x['id']==3000)['num']=99998
        sv.commit()
        body = self.end_request(self.begin(), [])
        result = self.end(body)
        self.assertEqual((result[2], c.decode(result[1])[5]), (0,[1]))
        after = sv.reload()
        self.assertEqual([after['main'][k] for k in ('scoin','exp','stamina')], [100000000,1000,154])
        self.assertEqual(next(x['num'] for x in after['materials'] if x['id']==3000),99999)
        receipt=after['stage_runtime']['settlements'][-1]
        self.assertEqual(next(x['num'] for x in receipt['credited_drops'] if x['item_id']==3000),1)
        self.assertEqual(self.end(body),result)
        self.assertEqual(after,sv.reload())

    def test_default_growth_and_explicit_capacity(self):
        state=self.ctx.save.reload()
        self.assertEqual(rr.equipment_limit(state),2500)
        state['main'].update(level=1,auto_equipment_limit=500,equipment_size_limit=500)
        for level,limit in ((1,500),(40,1487),(80,2500)):
            state['main']['level']=level
            rr.sync_capacity(state)
            self.assertEqual(rr.equipment_limit(state),limit)
        state['main']['equipment_size_limit']=700
        rr.sync_capacity(state)
        self.assertEqual(rr.equipment_limit(state),700)
        state['weapons']=[{}]*2600
        self.assertGreaterEqual(rr.equipment_limit(state),2600)

    def test_earned_vs_strict_vs_signin(self):
        st=self.ctx.save.reload()
        st['main']['scoin']=99999999
        reward={'scoin':10,'items':[dict(id=3000,kind='material',count=4)]}
        st['materials']=[dict(id=3000,num=99999)]
        before=deepcopy(st)
        with self.assertRaises(ValueError):
            missions_mail.grant_reward(st,reward,{},c)
        self.assertEqual(before,st)
        wire,pending=missions_mail.grant_reward_with_capacity(deepcopy(st),reward,{},c)
        self.assertEqual(pending,dict(scoin=9,items=reward['items']))
        self.assertEqual(wire,missions_mail.grant_earned(st,reward,{},c))
        self.assertEqual(c.decode(wire),{2:[1]})
        self.assertNotIn('signin_pending',st)

del _Existing
