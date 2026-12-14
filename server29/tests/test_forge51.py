import sys, tempfile, unittest, json
from pathlib import Path
from copy import deepcopy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_home_wire import g, live_client, recv_packet, frame29, ROOT
from modules29 import forge, battle_stage
from save29 import Save


def prepare(state, row):
    fields = b''
    state['main']['level'] = min(80,max(9, row['MinLevel']))
    state['materials'] = []
    uid = 100000
    for item in row['ForgeParaStr']:
        mid, count = item['itemMetaID'],item['itemNum']
        kind = {'material':1,'weapon':3,'stigmata':4}[battle_stage._classify_item(mid)]
        if kind==1:
            state['materials'].append(dict(id=mid,num=count))
            key = mid
        else:
            uid += 1
            state[forge.INVENTORY[kind]].append(dict(id=mid,level=item['itemLevel'],unique_id=uid,exp=0))
            key = uid
        fields += g.field(1,g.field(1,kind)+g.field(2,key)+g.field(3,count))
    if row['CurrencyId']:
        state['materials'].append(dict(id=row['CurrencyId'],num=row['CurrencyCost']))
    return g.field(1,row['ForgeId'])+g.field(2,fields)


class ForgeTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.path = self.root/'save.json'
        self.save = Save(self.path)

    def test_recipes(self):
        self.assertEqual(len(forge.RECIPES),150)
        base = deepcopy(self.save.data)
        for fid,row in forge.RECIPES.items():
            s = self.save.data = deepcopy(base)
            request = prepare(s,row)
            self.save.commit()
            if row['MinLevel'] > 80:
                self.assertIn(fid,(12030,14031))
                self.assertEqual(forge.create(self.save,request,g.CODEC,{})[2],2)
                continue
            expected_uid = max(a['unique_id'] for k in forge.INVENTORY.values() for a in s[k])+1
            self.assertEqual(forge.create(self.save,request,g.CODEC,{})[2],0,fid)
            result = self.save.reload()
            self.assertTrue(all(m['num']==0 for m in result['materials']),fid)
            minted = [a for k in forge.INVENTORY.values() for a in result[k] if a['unique_id']>=100001 or a['unique_id']==expected_uid]
            self.assertEqual([(a['unique_id'],a['id']) for a in minted],[(expected_uid,row['TargetId'])],fid)

    def test_reject(self):
        base = deepcopy(self.save.data)
        for reason,rc in [('level',2),('worn',5),('locked',7),('busy',12),('currency',13),('wrong',14),('full',1)]:
            s = self.save.data = deepcopy(base)
            row = forge.RECIPES[12011 if reason=='currency' else 12619 if reason=='full' else 11002]
            body = prepare(s,row)
            if reason=='level': s['main']['level']=1
            if reason=='locked': s['weapons'][-1]['is_protected']=True
            if reason=='busy': s['dormitory']={'facility_work':{'3':{'id':100001}}}
            if reason=='worn': s['avatars'][0]['weapon_unique_id']=100001
            if reason=='currency': s['materials'][-1]['num']-=1
            if reason=='wrong': s['weapons'][-1]['level']-=1
            if reason=='full': s['main']['equipment_size_limit']=len(s['weapons'])+len(s['stigmata'])
            self.save.commit()
            before=self.path.read_bytes()
            self.assertEqual(forge.create(self.save,body,g.CODEC,{})[2],rc,reason)
            self.assertEqual(before,self.path.read_bytes())

    def test_wire_no_quota(self):
        s=self.save.data
        body=prepare(s,forge.RECIPES[12619])
        s['materials'][0]['num']*=3
        self.save.commit()
        with live_client(self.root,self.path) as c:
            for _ in range(3):
                c.sendall(frame29.pack(1957,body))
                for code in (11,25,27,1956,1958):
                    pkt=recv_packet(c)
                    self.assertEqual(pkt['header']['cmd'],code)
                    if code==1956:self.assertEqual(len(g.decode(bytes.fromhex(pkt['body_hex']))[4]),150)
            c.sendall(frame29.pack(1957,body))
            self.assertEqual(g.decode(bytes.fromhex(recv_packet(c)['body_hex']))[1],[4])
        self.assertEqual(len([a for a in Save(self.path).data['stigmata'] if a['id']==30028]),3)
