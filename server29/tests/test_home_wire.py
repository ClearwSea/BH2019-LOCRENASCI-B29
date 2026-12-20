from contextlib import contextmanager
import json
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import time
import unittest

import frame29
import game29 as g
from test_server29 import CAPTURE, recv_packet

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def live_client(output, path):
    http, tcp = g.start(output, path, 0, 0)
    threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (http, tcp)]
    for thread in threads:
        thread.start()
    try:
        with socket.create_connection(tcp.server_address, timeout=3) as client:
            client.sendall(CAPTURE.read_bytes()[:388])
            recv_packet(client)
            client.sendall(frame29.pack(6, b''))
            recv_packet(client)
            yield client
    finally:
        for server in (http, tcp):
            server.shutdown()
            server.server_close()
        for thread in threads:
            thread.join()


class HomeWire(unittest.TestCase):
    def receive(self, client, command, retcode=0):
        packet = recv_packet(client)
        self.assertEqual(packet['header']['cmd'], command)
        fields = g.decode(bytes.fromhex(packet['body_hex']))
        self.assertEqual(fields[1], [retcode])
        return fields

    def test_guide_reports_both_modes_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            shutil.copyfile(ROOT / 'fixtures/save_v29.json', path)
            state = json.loads(path.read_text(encoding='utf8'))
            state['finished_guides'] = []
            path.write_text(json.dumps(state), encoding='utf8')
            with live_client(root, path) as client:
                for identity, force in ((9083, 0), (9083, 1), (10010, 0), (41001, 1)):
                    body = g.field(1, identity) + g.field(2, force)
                    for _ in range(2):
                        client.sendall(frame29.pack(129, body))
                        self.assertEqual(self.receive(client, 130)[2], [identity])
                before = path.read_bytes()
                client.sendall(frame29.pack(129, g.field(1, 9083) + g.field(1, 999999)))
                self.receive(client, 130, 1)
                self.assertEqual(path.read_bytes(), before)
            with live_client(root, path) as client:
                client.sendall(frame29.pack(127, b''))
                self.assertEqual(self.receive(client, 128)[2], [9083, 10010, 41001, 5002])
            self.assertEqual(json.loads(path.read_text(encoding='utf8'))['finished_guides'], [9083, 10010, 41001])

    def test_occupancy_updates_before_response(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            shutil.copyfile(ROOT / 'fixtures/save_v29_lv80.json', path)
            resident = g.field(1, 1011) + g.field(2, 101)
            with live_client(root, path) as client:
                client.sendall(frame29.pack(711, g.field(1, 101) + g.field(2, resident)))
                self.receive(client, 704)
                self.receive(client, 712)
            with live_client(root, path) as client:
                client.sendall(frame29.pack(703, g.field(1, 101)))
                house = g.decode(self.receive(client, 704)[2][0])
                self.assertEqual(g.decode(house[3][0])[4], [101])

    def test_island_guide_reward_and_collect_across_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            state = json.loads((ROOT / 'fixtures/save_v29_lv80.json').read_text(encoding='utf8'))
            state['island'] = {'collect_started_at': int(time.time()) - 65}
            balance = state['main']['scoin']
            path.write_text(json.dumps(state), encoding='utf8')
            # Body observed on device while requesting Island tutorial reward 9083.
            guide = frame29.pack(185, bytes.fromhex('08fb46'))
            collect = frame29.pack(181, b'')
            with live_client(root, path) as client:
                client.sendall(guide)
                reward = g.decode(self.receive(client, 186)[2][0])
                self.assertEqual(reward[2], [5500])
                item = g.decode(reward[7][0])
                self.assertEqual((item[1], item[2]), ([4001], [1]))
                self.receive(client, 11)
                self.receive(client, 27)
                client.sendall(frame29.pack(183, b''))
                self.assertEqual(self.receive(client, 184)[2], [4])
                client.sendall(collect)
                self.assertEqual(self.receive(client, 182)[2], [4])
                self.receive(client, 11)
                self.assertEqual(self.receive(client, 184)[2], [0])
            persisted = path.read_bytes()
            data = json.loads(persisted)
            self.assertEqual(data['main']['scoin'], balance + 5504)
            self.assertEqual(data['guide_reward_claimed'], [9083])
            self.assertIn({'id': 4001, 'num': 1}, data['materials'])
            with live_client(root, path) as client:
                client.sendall(guide)
                self.receive(client, 186, 1)
                client.sendall(collect)
                self.receive(client, 182, 1)
                client.sendall(frame29.pack(185, g.field(1, 999)))
                self.receive(client, 186, 1)
            self.assertEqual(path.read_bytes(), persisted)

    def test_engine_upgrade_replay_and_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'save.json'
            state = json.loads((ROOT / 'fixtures/save_v29_lv80.json').read_text(encoding='utf8'))
            state['main'].update(level=80, scoin=2000)
            state['materials'] = [{'id':4001,'num':1}]
            path.write_text(json.dumps(state), encoding='utf8')
            request = frame29.pack(158, g.field(1,1))
            before = int(time.time())
            with live_client(root,path) as client:
                client.sendall(request)
                self.receive(client,159)
                self.receive(client,11)
                self.receive(client,27)
                rows = self.receive(client,157)
                cabin = g.decode(rows[2][0])
                deadline = cabin[4][0]
                self.assertGreaterEqual(deadline,before+1800)
                self.assertLessEqual(deadline,int(time.time())+1800)
                self.assertEqual(cabin[2],[1])
            persisted = path.read_bytes()
            with live_client(root,path) as client:
                client.sendall(frame29.pack(156,b''))
                self.assertEqual(g.decode(self.receive(client,157)[2][0])[4],[deadline])
                client.sendall(request)
                self.receive(client,159,1)
            self.assertEqual(path.read_bytes(),persisted)
