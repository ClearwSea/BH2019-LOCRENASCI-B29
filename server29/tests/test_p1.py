import json, shutil, socket, tempfile, threading, unittest
from pathlib import Path
from test_server29 import ROOT, FIXTURES, SCRATCH, CAPTURE, recv_packet
import server29 as s
import frame29

class P1WireTests(unittest.TestCase):
    def test_equipment_and_readonly_commands_across_restart(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root=Path(td); save=root/'save.json'; shutil.copyfile(FIXTURES/'save_v29_lv80.json',save)
            def cycle(change):
                http,tcp=s.start(root,save,0,0)
                threads=[threading.Thread(target=x.serve_forever,daemon=True) for x in (http,tcp)]
                for t in threads: t.start()
                try:
                    with socket.create_connection(tcp.server_address,timeout=2) as conn:
                        conn.settimeout(2); conn.sendall(CAPTURE.read_bytes()[:388]); self.assertEqual(recv_packet(conn)['header']['cmd'],5)
                        conn.sendall(frame29.pack(6,b'')); self.assertEqual(recv_packet(conn)['header']['cmd'],7)
                        def request(cmd,body,updates=()):
                            conn.sendall(frame29.pack(cmd,body))
                            for expected_cmd, expected_value in updates:
                                observed=recv_packet(conn)
                                self.assertEqual(observed['header']['cmd'],expected_cmd)
                                snapshot=s.decode(bytes.fromhex(observed['body_hex']))
                                self.assertEqual(snapshot[1],[0])
                                if expected_cmd == 25:
                                    fields=s.decode(snapshot[2][0])
                                    self.assertEqual(fields[expected_value[0]],[expected_value[1]])
                            packet=recv_packet(conn)
                            return packet['header']['cmd'],s.decode(bytes.fromhex(packet['body_hex']))
                        if change:
                            cmd,body=request(39,s.field(1,101)+s.field(2,1)+s.field(3,3),((25,(6,3)),(27,None))); self.assertEqual((cmd,body[1]),(40,[0]))
                            cmd,body=request(39,s.field(1,101)+s.field(2,1)+s.field(3,999)); self.assertEqual((cmd,body[1]),(40,[3]))
                            for owned_stigmata in (0, 2):
                                cmd,body=request(39,s.field(1,101)+s.field(2,2)+s.field(3,owned_stigmata),
                                                 ((25,(7,owned_stigmata)),(27,None)))
                                self.assertEqual((cmd,body[1]),(40,[0]))
                            # P1 device Chapter 1 sent 31 stages at each of three difficulties.
                            stage_ids = [base + index for base in (10100, 20100, 30100)
                                         for index in range(1, 32)]
                            cmd, body = request(60, b''.join(s.field(1, stage) for stage in stage_ids))
                            self.assertEqual((cmd, body[1]), (61, [0]))
                            stages = [s.decode(item) for item in body[2]]
                            self.assertEqual([stage[1][0] for stage in stages], stage_ids)
                            self.assertEqual(stages[0][2], [4001, 3000, 30001])
                            self.assertEqual([s.decode(drop) for drop in stages[0][10]], [
                                {1: [4001], 2: [0], 3: [6]}, {1: [3000], 2: [0], 3: [1]},
                                {1: [5005], 2: [0], 3: [2]}, {1: [120010], 2: [0], 3: [3]},
                                {1: [1001], 2: [0], 3: [3]},
                            ])
                            cmd,body=request(1113,b'')
                            self.assertEqual((cmd,body[1]),(1114,[0]))
                            schedules = [s.decode(v) for v in body[2]]
                            self.assertEqual({r[1][0] for r in schedules}, {1,2,3,5,7,8,9,2042})
                            schedule = next(r for r in schedules if r[1] == [2])
                            self.assertEqual((schedule[1],schedule[4],schedule[8]),([2],[0],[2]))
                            self.assertLess(schedule[2][0],schedule[3][0])
                            for cmd,rc in ((201,0),(62,0),(600,0),(851,0)):
                                response,body=request(cmd,bytes.fromhex('08011064') if cmd==62 else b''); self.assertEqual(response,cmd+1); self.assertEqual(body[1],[rc])
                                if cmd == 62:
                                    standard=s.decode(body[2][0]); common=s.decode(standard[1][0]); self.assertEqual((standard[2],standard[3],body[11],body[12]),([280],[1101],[1],[100])); self.assertEqual(set(common),{1,2,3,4})
                                if cmd == 201:
                                    shop=s.decode(body[2][0]); self.assertEqual((shop[1],shop[2],shop[3],shop[4]),([1],[1],[b'BH2019_Shop_1'],[b'SpriteOutput/MaterialIcons/1001']))
                                    self.assertEqual(len(body[2]),8)
                                    self.assertEqual(s.decode(shop[5][0])[1][0],800001)
                        else:
                            _,body=request(24,s.field(1,101)); self.assertEqual(s.decode(body[2][0])[6],[3])
                finally:
                    for x in (http,tcp): x.shutdown(); x.server_close()
                    for t in threads: t.join()
            cycle(True); self.assertEqual(json.loads(save.read_text(encoding='utf8'))['avatars'][0]['weapon_unique_id'],3); cycle(False)
