import unittest
from test_openworld import DummySave, game29, ROOT, json
from modules29 import world_tech as tech,openworld as ow,story_missions as sm,router,presets_gm
c=game29.CODEC

class World56(unittest.TestCase):
    def setUp(self):
        self.save=DummySave(json.loads((ROOT/'fixtures/save_v29_lv80.json').read_bytes()))
        self.cat=json.loads((ROOT/'fixtures/p1_catalog.json').read_bytes())
        ow._ensure_ow(self.save.data)['finish_story_ids'].extend([101, 308])
        self.assertEqual(self.call(1059,c.field(1,2)),0)
    def call(self,cmd,req):
        return router.dispatch(cmd,self.save,req,c,self.cat)[2]
    def test_hq(self):
        ms=self.save.data['openworld']['maps']['2']
        self.assertEqual(ms['tech_level'],1)
        self.assertNotEqual(self.call(507,c.field(1,501)),0)
        ms=self.save.data['openworld']['maps']['2']
        self.assertEqual(self.call(503,c.field(1,501)),0)
        self.assertEqual(self.call(505,c.field(1,501)+c.field(2,1)),0)
        self.assertEqual(self.call(507,c.field(1,501)),0)
        self.assertEqual(ms['tech_level'],2)
        self.call(507,c.field(1,501))
        self.assertEqual(ms['tech_exp'],0)
        ms.update(active_quests=[dict(id=3101,status=ow.QUEST_FINISH)])
        for _ in range(2):
            self.assertEqual(self.call(533,c.field(1,2)+c.field(2,3101)),0)
        self.assertEqual(ms['tech_exp'],3500)
        self.assertEqual(self.call(509,c.field(1,555)+c.field(2,c.field(1,5402)+c.field(3,3))+c.field(3,2)),0)
        self.assertEqual(ms['tech_exp'],5000)
        def learn(i):return self.call(1057,c.field(1,2)+c.field(2,i))
        self.assertEqual([learn(i) for i in (5,202,201,201,202,301)],[1,1,0,1,0,1])
    def test_max(self):
        presets_gm.apply_full_preset(self.save)
        ms=ow._ensure_ow(self.save.data)['maps']['2']
        self.assertEqual(ms['tech_level'],20)
        self.assertNotIn(201,ms['unlock_skill_list'])
        self.assertGreaterEqual(ms['tech_skill_point'],sum(x[2] for x in tech.SKILLS.values()))
        tech.earn(ms,8)
        self.assertEqual(ms['tech_exp'],0)
    def test_chain(self):
        s=self.save.data
        s['mission_claims']=[r['id'] for step in sm.STEPS if step['id']<129 for r in step['missions']]
        s['exboss_runtime']={'bosses':{'1':{'score':20000}}}
        ms=s['openworld']['maps']['2']
        tech.earn(ms,1000)
        self.assertEqual(sm.projection(s)[0][95589],(3,15))
        s['mission_claims'] += [95588,95589]
        s['stages']=[]
        self.assertEqual(sm.projection(s)[0][95591],(2,0))
        s['stages']=[dict(id=i,progress=1) for i in (20104,20107,20108,10110)]
        for mid in (95590,95591):
            self.assertEqual(self.call(114,c.field(1,mid)),0)
        self.assertIn(95592,sm.projection(self.save.data)[0])
