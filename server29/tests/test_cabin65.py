import unittest
from test_venture58 import Venture58 as Base
from modules29 import home, home_full as h
from game29 import CODEC as c
from save29 import Save


class Cabin65(unittest.TestCase):
    setup_context = Base.setup_context
    setUp = Base.setUp
    call = Base.call

    def level(self, value):
        self.sv.reload()['island']['cabin_levels']={'2':value}
        self.sv.commit()
        self.sv=Save(self.path)
        reply=home.island(self.sv,b'',c,self.ctx.catalog)
        row=next(c.decode(x) for x in c.decode(reply[1])[2] if c.decode(x)[1]==[2])
        nodes=home.cabin_tech_nodes(self.sv.data,2)
        self.assertEqual(len(row.get(5,[])),len(nodes))
        return sum(n['PowerCost'] for n in nodes.values())

    def test_reactivate(self):
        self.level(4)
        for y in (0,1):
            self.assertEqual(self.call(h.add_cabin_tech,2,0,y),0)
        self.assertEqual(self.level(1),10)
        self.assertEqual(self.call(h.add_cabin_tech,2,0,1),5)
        self.assertEqual(self.level(4),20)
        self.assertEqual(self.call(h.add_cabin_tech,2,0,1),0)
        self.assertEqual(len(self.sv.reload()['island']['cabin_techs']['2']),2)

    def test_reset_active_only(self):
        self.level(4)
        for y in (0,1):
            self.assertEqual(self.call(h.add_cabin_tech,2,0,y),0)
        self.level(1)
        s=self.sv.reload()
        s['main']['scoin']=10000
        self.sv.commit()
        self.assertEqual(self.call(h.reset_cabin_tech,2),0)
        self.assertEqual(self.sv.reload()['main']['scoin'],10000-home.CABIN_TECH_NODES[2,0,0]['ResetSCoin'])
        self.assertEqual(self.level(1),0)
        self.assertNotEqual(self.call(h.reset_cabin_tech,2),0)
        self.assertEqual(self.level(4),10)
        self.assertIn((0,1),home.cabin_tech_nodes(self.sv.data,2))

    def test_catalog(self):
        for (k,x,y),node in home.CABIN_TECH_NODES.items():
            level=node['UnlockLevel']
            if level<=1: continue
            island={'cabin_levels':{str(k):level-1},'cabin_techs':{str(k):[dict(pos_x=x,pos_y=y)]}}
            self.assertFalse(home.cabin_tech_nodes({'island':island},k))
            island['cabin_levels'][str(k)]=level
            self.assertIn((x,y),home.cabin_tech_nodes({'island':island},k))

del Base
