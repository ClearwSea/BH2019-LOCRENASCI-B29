import unittest
from test_main_story_drops import MainStoryDropTests as Existing
from modules29 import awake, presets_gm, avatar_equip, battle_stage
from game29 import CODEC as c
from save29 import Save


class Awake62(unittest.TestCase):
    setUp = Existing.setUp

    def test_pairs(self):
        sv = self.ctx.save
        presets_gm.apply_full_preset(sv)
        self.assertEqual((len(awake.PAIRS),len(awake.LINKS)),(12,72))
        for pair in awake.PAIRS:
            left,right = pair['avatarIDList']
            body = c.field(1,10101)+c.field(2,left)+c.field(2,right)
            self.assertNotEqual(battle_stage.begin(sv,body,c,self.ctx.catalog)[2],0)
        for left,right in awake.LINKS:
            for src,dst in ((left,right),(right,left)):
                a=dict(id=src[0],star=5,level=80,exp=2)
                b=dict(id=dst[0],star=5,level=30)
                awake.set_level(a,*src[1:],1)
                state=dict(avatars=[a,b])
                awake.sync(state)
                awake.sync(state)
                self.assertEqual((b['level'],b['exp']),(80,2))
                self.assertEqual(len(b['skill_list']),1)
                sub=b['skill_list'][0]['sub_skill_list'][0]
                self.assertEqual((sub['sub_skill_id'],sub['level']),(dst[2],1))

    def test_gate_and_charge(self):
        sv=self.ctx.save
        presets_gm.apply_full_preset(sv)
        s=sv.reload()
        by={a['id']:a for a in s['avatars']}
        by[103]['star']=3
        by[113]['star']=5
        awake.set_level(by[113],344,3410,25)
        sv.commit()
        self.assertLess(next((sub['level'] for skill in by[103].get('skill_list',[]) for sub in skill['sub_skill_list'] if sub['sub_skill_id']==309),0),25)
        by[103]['star']=5
        sv.commit()
        other=next(a for a in Save(self.path).reload()['avatars'] if a['id']==103)
        self.assertEqual(other['skill_list'][0]['sub_skill_list'][0]['level'],25)
        s=sv.reload()
        for a in s['avatars']:
            a['star']=5
        sv.commit()
        for aid,sid,sub in ((201,51,501),(211,171,1701)):
            body=c.field(1,aid)+c.field(2,sid)+c.field(3,sub)
            self.assertEqual(avatar_equip.skill_up(sv,body,c,self.ctx.catalog)[2],0)
        for a in sv.reload()['avatars']:
            if a['id'] in (201,211):
                self.assertEqual(a['skill_list'][0]['sub_skill_list'][0]['level'],2)
del Existing
