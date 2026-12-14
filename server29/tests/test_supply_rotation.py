import json
import unittest
from test_server29 import FIXTURES
from modules29 import supply_rotation as rot

class Themes(unittest.TestCase):
    def test_every_poster_and_channel(self):
        data=json.loads((FIXTURES/'growth_catalog.json').read_text('utf8'))['records']
        valid={kind:{r['ID'] for r in data[name]} for kind,name in [('weapon','WeaponData'),('stigmata','StigmataData')]}
        valid['avatar_card']={r['card'] for r in rot.CARDS.values()}
        self.assertEqual(len(rot.THEMES),68)
        self.assertEqual(rot.pools({}),rot.BASE)
        for key,t in rot.THEMES.items():
            if key.startswith('E'):
                self.assertEqual(rot.CARDS[t['ids'][0]]['star'],3)
                for slot in 'ab':
                    self.assertIn(t[slot],rot.THEMES)
            for ch in (['5'] if key.startswith('E') else ['3','7','12']):
                p=rot.configure(ch,key)
                rare={r['id'] for r in p['guarantee']}
                self.assertEqual(len(rare),len(p['guarantee']))
                expected={rot.CARDS[i]['card'] for i in t['ids']} if ch=='5' else set(t['ids'])
                self.assertLessEqual(expected,rare)
                self.assertEqual(rare,{r['id'] for r in p['rewards'] if r['rare']})
                self.assertEqual(sum(r['weight'] for r in p['rewards']),{'5':622,'12':606}.get(ch,620))
                for item in p['rewards']:
                    if item['kind']!='material':
                        self.assertIn(item['id'],valid[item['kind']])


    def test_maximum_pity_all_rotations(self):
        for key,theme in rot.THEMES.items():
            state={}
            if key.startswith('E'):
                p=rot.configure('5',key)
                self.assertEqual(rot.choose(state,5,p,10,100,None)['id'],p['target'])
                self.assertEqual(rot.progress(state,5,p,p['target'],100),0)
                continue
            p=rot.configure('7',key)
            up=0
            for cycle in range(2):
                obtained=set()
                for i in range(200):
                    up+=1
                    item=rot.choose(state,7,p,10,up,lambda rows: rows[-1])['id']
                    if item in theme['ids']: obtained.add(item)
                    up=rot.progress(state,7,p,item,up)
                self.assertEqual(obtained,set(theme['ids']))
                self.assertEqual(rot.collected(state,p),set())
                self.assertEqual(up,0)

    def test_duplicate_does_not_restart_set_and_aliases_share(self):
        p=rot.configure('7','P25')
        state={}
        for item in p['display_key_items'][:3]:
            self.assertEqual(rot.progress(state,7,p,item,1),0)
        self.assertEqual(rot.progress(state,7,p,item,49),49)
        self.assertFalse(rot.collected(state,rot.configure('7','P29')))
        other=rot.configure('7','P28b')
        self.assertEqual(rot.choose(state,7,other,1,50,lambda x:x[0])['id'],p['display_key_items'][3])
        self.assertEqual(len(rot.collected(state,p)),3)

    def test_log_bounded(self):
        state={}
        p=rot.configure('7','P29')
        for n in range(101):
            rot.record(state,'7',p,[(p['guarantee'][0],0,None)]*10,n)
        log=state['supply_history']['7']
        self.assertEqual((len(log),log[0][0],log[-1][1]),(1000,1,'P29'))

    def test_transaction(self):
        from save29 import Save
        from modules29 import shop_supply as econ
        from test_server29 import SCRATCH
        import server29 as s
        import tempfile
        from unittest.mock import patch
        from pathlib import Path
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            path=Path(td)/'save.json'
            d=json.loads((FIXTURES/'save_v29_lv80.json').read_text('utf8'))
            d.update(gacha_random=123,gacha_pity={'7':49},gacha_ten_pity={'3':8,'12':6})
            d['main'].update(hcoin=3000,equipment_size_limit=len(d['weapons'])+len(d['stigmata'])+1)
            path.write_text(json.dumps(d),'utf8')
            save=Save(path)
            def run(n):
                return econ.draw(save,s.field(1,7)+s.field(2,n)+s.field(3,1)+s.field(4,123),s.CODEC,None)[2]
            before=path.read_bytes()
            with patch('modules29.shop_supply.secrets.choice',side_effect=lambda rows:rows[-1]):
                self.assertNotEqual(run(10),0)
                self.assertEqual(path.read_bytes(),before)
                self.assertEqual(run(1),0)
                self.assertNotEqual(run(1),0)
            state=Save(path).reload()
            self.assertEqual(state['main']['hcoin'],2720)
            self.assertEqual(state['gacha_ten_pity'],{'7':0,'3':8,'12':6})
            self.assertEqual(len(state['supply_history']['7']),1)
            self.assertEqual(state['supply_history']['7'][0][2],31911)
            self.assertEqual(rot.collected(state,rot.configure('7','P29')),{31911})
