import json
from pathlib import Path
import tempfile
import unittest

import frame29
import game29 as g
from modules29 import shop29
from test_home_wire import live_client
from test_server29 import recv_packet

FIXTURE = Path(__file__).resolve().parents[1] / 'fixtures/save_v29_lv80.json'


class ShopRefreshWire(unittest.TestCase):
    def receive(self, client, cmd, rc=0):
        packet = recv_packet(client)
        self.assertEqual(packet['header']['cmd'], cmd)
        fields = g.decode(bytes.fromhex(packet['body_hex']))
        self.assertEqual(fields[1], [rc])
        return fields

    def test_buy_refresh_cold_and_rejections(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            state = json.loads(FIXTURE.read_text(encoding='utf8'))
            state['main']['hcoin'] = 10000
            state['main']['scoin'] = 100000
            state['materials'] = [{'id': 1101, 'num': 1}]
            path.write_text(json.dumps(state), encoding='utf8')
            with live_client(root, path) as client:
                gid=shop29._visible_goods_for_shelf(state,1)[0]
                client.sendall(frame29.pack(203, g.field(1, 1) + g.field(2, gid)))
                for cmd in (11, 25, 27):
                    self.receive(client, cmd)
                self.receive(client, 204)
                # Refresh materials -> second page
                client.sendall(frame29.pack(205, g.field(1, 1)))
                self.receive(client, 206)
                self.receive(client, 27)
                shelves = self.receive(client, 202)
                first = g.decode(shelves[2][0])
                self.assertEqual(first[1], [1])
                self.assertEqual(first[7], [1])
                self.assertEqual(first[11], [1])
                first_after = g.decode(first[5][0])[1][0]
            saved = json.loads(path.read_text(encoding='utf8'))
            self.assertEqual(saved['main']['scoin'], 98000)
            self.assertEqual(saved['shop_runtime']['refresh_counts']['1'], 1)
            with live_client(root, path) as client:
                client.sendall(frame29.pack(201, b''))
                first = g.decode(self.receive(client, 202)[2][0])
                self.assertEqual(first[7], [1])
                self.assertEqual(g.decode(first[5][0])[1][0], first_after)
                # Native links must still see the single item after rotating groups.
                self.assertIn(gid, [g.decode(row)[1][0] for row in first[5]])
                # A product from another shelf is still rejected.
                client.sendall(frame29.pack(203, g.field(1, 2) + g.field(2, gid)))
                self.receive(client, 204, 2)
                # Invalid shelf refresh returns FAIL (1)
                client.sendall(frame29.pack(205, g.field(1, 99)))
                self.receive(client, 206, 1)
            self.assertEqual(json.loads(path.read_text(encoding='utf8')), saved)

    def test_refresh_limit_is_atomic(self):
        from save29 import Save
        from modules29 import shop_supply, shop29
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'save.json'
            state = json.loads(FIXTURE.read_text(encoding='utf8'))
            state['shop_runtime'] = {'day': shop29._today_str(), 'refresh_counts': {'1': shop29.MAX_MANUAL_REFRESH}, 'offsets': {'1': 0}}
            path.write_text(json.dumps(state), encoding='utf8')
            save = Save(path)
            before = path.read_bytes()
            self.assertEqual(shop_supply.refresh(save, g.field(1, 1), g.CODEC, None)[2], 1)
            self.assertEqual(path.read_bytes(), before)
