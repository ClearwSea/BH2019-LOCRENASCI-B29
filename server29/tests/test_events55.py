import unittest
from unittest.mock import patch
from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import avatar_equip, presets_gm as gm, shop_supply as supply, story_missions as missions
from game29 import CODEC as c
from save29 import Save

class Events55(unittest.TestCase):
    setUp=Existing.setUp
    def starter(self):
        sv=self.ctx.save
        gm.reset_account(sv)
        gm.grant(sv,dict(levels={'player':25},resources={'friends_point':10000}))
        st=sv.reload()
        st['mission_claims']=[r['id'] for s in missions.STEPS if s['id']<17 for r in s['missions']]
        st['avatars'].append(dict(id=102,star=0,fragment=29))
        sv.commit()
        return sv

    def test_supply_unlock_reload_and_claim_once(self):
        sv=self.starter()
        self.assertEqual(supply.gacha(sv,c.field(1,1),c,self.ctx.catalog)[2],0)
        req=c.field(1,1)+c.field(2,1)+c.field(4,sv.reload()['gacha_random'])
        with patch.object(supply.secrets,'choice',side_effect=lambda rows:next(x for x in rows if x['id']==10102)):
            self.assertEqual(supply.draw(sv,req,c,self.ctx.catalog)[2],0)
        self.assertEqual(sv.reload()['story_mission_events']['213:10102'],1)
        self.assertEqual(avatar_equip.star_up(sv,c.field(1,102),c,self.ctx.catalog)[2],0)
        sv=Save(self.path)
        self.assertEqual(missions.projection(sv.reload())[0][95339],(3,1))
        self.assertEqual([missions.claim(sv,95339,c,self.ctx.catalog)[2] for _ in range(2)],[0,3])

    def test_gm_split_and_legacy_floor(self):
        sv=self.starter()
        st=sv.reload()
        a=next(x for x in st['avatars'] if x['id']==102)
        a['fragment']=0
        # R121 preserves the 29 fragments already observed before spending.
        self.assertEqual(missions.projection(st)[0][95339],(3,1))
        st['story_earned'].remove(95339)
        self.assertEqual(missions.projection(st)[0][95339],(2,0))
        gm.grant(sv,dict(items=[dict(kind='avatar_card',id=60102,count=1)]))
        st=sv.reload()
        next(x for x in st['avatars'] if x['id']==102)['fragment']=0
        st.pop('story_mission_events',None)
        self.assertEqual(missions.projection(st)[0][95339],(3,1))
        sv.commit()
        gm.grant(sv,dict(items=[dict(kind='avatar_card',id=60102,count=1)]))
        self.assertEqual(sv.reload()['story_mission_events']['213:10102'],1)

del Existing
