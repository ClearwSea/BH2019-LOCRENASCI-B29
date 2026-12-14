from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import game29 as g
from modules29 import dorm_food, local_modes, router
from save29 import Save
from test_home_wire import ROOT, live_client, frame29, recv_packet


class Lunch(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / 'save.json'
        shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', self.path)
        self.save = Save(self.path)
        self.save.data['main']['stamina'] = 200
        self.save.commit()

    def take(self):
        return router.dispatch(1631, self.save, b'', g.CODEC, {})

    def test_comfort_day_and_retry(self):
        for i, threshold in enumerate((0,300,800,1500,2400,3500,4800,6300)):
            self.assertEqual(dorm_food.reward(threshold), 10 + 5*i)
            if i:
                self.assertEqual(dorm_food.reward(threshold-1), 5 + 5*i)
        with patch.object(local_modes, '_now', return_value=datetime(2026,12,14,3,59,59,tzinfo=local_modes.ZONE)):
            with ThreadPoolExecutor(2) as workers:
                self.assertEqual(sorted(workers.map(lambda _: self.take()[2], range(2))), [0,2])
            self.save = Save(self.path)
            self.assertEqual(self.save.data['main']['stamina'], 210)
            before = self.path.read_bytes()
            self.assertEqual(self.take()[2], 2)
            self.assertEqual(before,self.path.read_bytes())
        with patch.object(local_modes, '_now', return_value=datetime(2026,12,14,4,tzinfo=local_modes.ZONE)):
            self.assertEqual(self.take()[2], 0)
            self.assertEqual(self.save.reload()['main']['stamina'], 220)

    def test_overflow_and_power(self):
        self.save.data['main']['stamina'] = 0xffffffff
        self.save.data.setdefault('dormitory', {})['power'] = 0
        self.save.commit()
        before = self.path.read_bytes()
        self.assertEqual(self.take()[2], 1)
        self.assertEqual(self.path.read_bytes(),before)
        self.save.data['main']['stamina'] = 200
        self.save.commit()
        self.assertEqual(self.take()[2], 0)
        self.assertEqual(self.save.reload()['dormitory']['power'],0)

    def test_wire_and_cold_retry(self):
        def receive(client, cmd, rc):
            packet = recv_packet(client)
            self.assertEqual(packet['header']['cmd'],cmd)
            fields = g.decode(bytes.fromhex(packet['body_hex']))
            self.assertEqual(fields[1],[rc])
            return fields
        with live_client(self.root, self.path) as client:
            for cmd, rc in ((243, 1), (273, 1), (717, 2), (733, 1), (739, 1), (1109, 3)):
                client.sendall(frame29.pack(cmd,b''))
                receive(client, cmd+1, rc)
            client.sendall(frame29.pack(1631,b''))
            receive(client,11,0)
            stamp = receive(client,1632,0)[2]
        with live_client(self.root, self.path) as client:
            client.sendall(frame29.pack(1631,b''))
            self.assertEqual(receive(client,1632,2)[2],stamp)
            client.sendall(frame29.pack(701,g.field(1,3)))
            self.assertEqual(receive(client,702,0)[15],stamp)
        self.assertEqual(json.loads(self.path.read_bytes())['main']['stamina'],210)

    def test_training_sp_and_gear_are_not_shared(self):
        from modules29 import core_login
        from test_growth import CAT, equipment
        state = self.save.data
        avatar = state['avatars'][0]
        avatar.update(star=5,level=80,skill_list=[],dorm_skill_point=2)
        state['main'].update(skill_point=1,scoin=100000)
        state['materials']=[dict(id=3000,num=1)]
        state.setdefault('dormitory',{})['facility_work']={'3':dict(id=3,begin_time=1)}
        self.save.commit()
        body = g.field(1,101)+g.field(2,11)+g.field(3,101)
        self.assertEqual(router.dispatch(50,self.save,body,g.CODEC,CAT)[2],0)
        self.assertEqual(self.save.reload()['main']['skill_point'],0)
        response = core_login.avatar_data(self.save,g.field(1,101),g.CODEC)[1]
        self.assertEqual(g.decode(g.decode(response)[2][0])[16],[0])
        before = self.path.read_bytes()
        cases = [(31,equipment(3,3,3000,1)),(179,g.field(1,3)+g.field(2,3)),
                 (33,g.field(1,g.field(1,g.field(1,3)+g.field(2,3))))]
        for cmd, body in cases:
            self.assertNotEqual(router.dispatch(cmd,self.save,body,g.CODEC,CAT)[2],0)
        self.assertEqual(before,self.path.read_bytes())

    def test_cold_expiry_and_comfort_inventory(self):
        from modules29 import home, home_full
        state=self.save.data
        state['island']={'cabin_upgrades':{'1':100,'3':200}}
        state['dormitory']={}
        home.seed_dorm_starter(state['dormitory'])
        self.assertEqual(home_full.dorm_comfort(state),206)
        state['dormitory']['depot']['140001']-=1
        state['dormitory']['room_furniture']={'1011':[list(v) for v in home._DEFAULT_SURFACES]+[[140001,0,0,0,0]]}
        self.assertEqual(home_full.dorm_comfort(state),206)
        self.save.commit()
        with patch.object(home.time,'time',return_value=101):
            for _ in range(2):
                _,data,rc=home.island(self.save,b'',g.CODEC,{})
                self.assertEqual(rc,0)
                row = g.decode(g.decode(data)[2][0])
                self.assertEqual((row[2],row[4]),([2],[0]))
            self.assertEqual(self.save.reload()['island']['cabin_upgrades'],{'3':200})
            self.assertNotEqual(home_full.finish_cabin_level_up(self.save,g.field(1,1),g.CODEC,{})[2],0)
