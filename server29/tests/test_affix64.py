import json
import unittest
from copy import deepcopy
from test_r47_equipment import CATALOG, growth
import test_editor_api29 as editor
from modules29 import p9_growth, avatar_equip
from save29 import Save
from game29 import CODEC as c


class Affix64(unittest.TestCase):
    setUp = editor.PortableEditorTests.setUp
    tearDown = editor.PortableEditorTests.tearDown

    def add(self, pending):
        s = self.api.save.reload()
        self.api._apply(s,dict(op='equipment_add',kind='stigmata',id=30007))
        item=s['stigmata'][-1]
        item.update(slot_num=2,is_affix_identify=True,promote_times=2,refine_value=4,
                    rune_list=[dict(rune_id=i,strength_percent=90) for i in (30111,30151)],
                    wait_select_rune_list=[dict(rune_id=i,strength_percent=80) for i in (30151,30111)] if pending else [])
        return s,item

    def test_edit(self):
        for pending in (False,True):
            s,item=self.add(pending)
            uid=item['unique_id']
            s['stigmata_affixes']={str(uid):{'promote_times':2}}
            expected=dict(deepcopy(item),id=30008)
            self.api._apply(s,dict(op='equipment_edit',unique_id=uid,id=30008))
            self.api._validate(s)
            self.api.save.commit()
            sv=Save(self.path)
            self.assertEqual(sv.data['stigmata'][-1],expected)
            self.assertIn(str(uid),sv.data['stigmata_affixes'])
            self.assertEqual(p9_growth.identify(sv,c.field(1,uid),c,CATALOG)[2],3)
            self.assertEqual(sv.reload()['stigmata'][-1],expected)

    def test_legacy(self):
        s,item=self.add(True)
        item['is_affix_identify']=False
        self.path.write_text(json.dumps(s),encoding='utf8')
        before=self.path.read_bytes()
        sv=Save(self.path)
        self.assertEqual(sv.data['stigmata'][-1],dict(item,is_affix_identify=True))
        self.assertEqual(self.path.read_bytes(),before)
        sv.commit()
        self.assertTrue(Save(self.path).data['stigmata'][-1]['is_affix_identify'])

    def test_evolve(self):
        s,item=self.add(False)
        row=self.api.rows['StigmataData'][30007]
        item['level']=row['maxLv']
        s['main']['scoin']=1000000
        mats=[tuple(map(int,x.split(':'))) for x in row['evoMaterial'] if not x.startswith('0:')]
        s['materials']=[dict(id=i,num=n) for i,n in mats]
        self.api.save.commit()
        body=growth(4,item['unique_id'],*mats)
        self.assertEqual(avatar_equip.equipment_evo(self.api.save,body,c,CATALOG)[2],0)
        self.assertEqual(Save(self.path).data['stigmata'][-1],dict(item,id=30008,level=1))

