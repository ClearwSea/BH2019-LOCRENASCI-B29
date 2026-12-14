import sys
import tempfile
import unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import shutil

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_home_wire import live_client, ROOT, recv_packet, frame29, g
from modules29 import material_use as use, presets_gm


class Bag(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.path = self.root/'test.json'
        shutil.copyfile(ROOT/'fixtures/save_v29_lv80.json',self.path)
        self.ctx = g.Context(self.root,self.path)
        self.save = self.ctx.save
        self.save.data['materials'] = [dict(id=i,num=2) for i in (3123,3124,7425,901,5416,7025)]
        self.save.commit()

    def call(self, i, n=1, opt=0):
        return use.use(self.save,g.field(1,i)+g.field(2,n)+g.field(3,opt),g.CODEC,self.ctx.catalog)

    def amounts(self):
        return {r['id']:r['num'] for r in self.save.reload()['materials']}

    def test_batch_and_fixed(self):
        with patch.object(use.secrets,'randbelow',return_value=3):
            _,body,rc = self.call(3124,2)
        self.assertEqual((rc,len(g.decode(body)[3]),self.amounts()[3122]),(0,2,10))
        self.assertEqual(self.call(5416,2)[2],0)
        self.assertEqual(self.amounts()[5],8400)
        self.assertEqual(self.call(7025)[2],0)

    def test_reject_and_select(self):
        original = self.path.read_bytes()
        for i,n,opt in [(901,1,0),(7425,1,1),(7425,1,0),(3123,1,2),(3123,3,0),(3123,0,0)]:
            self.assertNotEqual(self.call(i,n,opt)[2],0)
            self.assertEqual(original,self.path.read_bytes())
        self.assertEqual(self.call(7425,2,200364)[2],0)
        self.assertEqual(self.amounts()[4004],2)

    def test_rollback_and_concurrent(self):
        cap = presets_gm.ROWS['MaterialData'][3110]['quantityLimit']
        self.save.data['materials'].append(dict(id=3110,num=cap-1))
        self.save.commit()
        original = self.path.read_bytes()
        self.assertNotEqual(self.call(3123,2)[2],0)
        self.assertEqual(original,self.path.read_bytes())
        with ThreadPoolExecutor(2) as ex:
            self.assertEqual(sum(r[2]==0 for r in ex.map(self.call,[3123,3123])),1)
        self.assertEqual((self.amounts()[3110],self.amounts()[3123]),(cap,1))

    def test_wire_and_reopen(self):
        with live_client(self.root,self.path) as client:
            for cmd in (1604,1608,1612,1614,1616,1618,1664,1666,1670,1672,1674,1676,251):
                client.sendall(frame29.pack(cmd,b''))
                packet=recv_packet(client)
                self.assertEqual(packet['header']['cmd'],cmd+1)
                self.assertNotEqual(g.decode(bytes.fromhex(packet['body_hex']))[1],[0])
            client.sendall(frame29.pack(251,g.field(1,3123)+g.field(2,2)))
            for expected in (11,25,27,252):
                p = recv_packet(client)
                self.assertEqual(p['header']['cmd'],expected)
            self.assertEqual(g.decode(bytes.fromhex(p['body_hex']))[1],[0])
        self.assertEqual((self.amounts()[3110],self.amounts()[3123]),(2,0))
        self.assertEqual(self.call(3123)[2],2)
