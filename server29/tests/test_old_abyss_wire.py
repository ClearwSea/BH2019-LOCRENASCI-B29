"""Regression coverage for the offline JP old Abyss client."""
import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
import frame29
import game29 as c
import server29
from modules29 import endless


class OldAbyssWire(unittest.TestCase):
    def test_progress_is_pushed_before_reentry_and_after_claim(self):
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            path = root / 'save.json'
            state = json.loads((FIXTURES / 'save_v29_lv80.json').read_bytes())
            state.setdefault('local_snapshots', {}).pop('endless_data', None)
            rt, _, _ = endless._ensure_runtime(state)
            rt.update(progress=1, max_progress=1, active={'floor': 2}, hp=[])
            path.write_text(json.dumps(state), encoding='utf8')
            servers = server29.start(root, path, 0, 0)
            for srv in servers:
                threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                with socket.create_connection(servers[1].server_address, timeout=3) as sock:
                    def send(cmd, body=b''):
                        sock.sendall(frame29.pack(cmd, body))

                    def read(cmd):
                        pkt = recv_packet(sock)
                        self.assertEqual(pkt['header']['cmd'], cmd)
                        return c.decode(bytes.fromhex(pkt['body_hex']))

                    sock.sendall(CAPTURE.read_bytes()[:388])
                    read(5)
                    send(6)
                    read(7)
                    aid = next(a['id'] for a in state['avatars'] if a.get('star'))
                    send(143, c.field(1, 1) + c.field(3, c.field(1, aid) + c.field(2, 0)))
                    self.assertEqual(read(144)[2], [2])
                    early = c.decode(read(151)[1][0])
                    self.assertEqual([early[i][0] for i in (1, 2, 6, 10)], [state['uid'], 2, 2, 0])
                    dead = read(150)
                    self.assertEqual(c.decode(dead[2][0])[4], [1])
                    inventory = [c.decode(row) for row in read(152)[1]]
                    self.assertIn({1:[70002], 2:[2]}, inventory)
                    read(11)
                    send(141, c.field(1, aid))
                    self.assertEqual(read(142)[1], [1])
                    self.assertEqual(read(150), dead)
                    send(1201, c.field(1, 1))
                    self.assertEqual(read(1202)[4], [43701])
                    late = c.decode(read(151)[1][0])
                    self.assertEqual(late, {**early, 10: [2]})
                    read(11)
                    read(27)
                    send(1201, c.field(1, 1))
                    self.assertNotIn(4, read(1202))
                    self.assertEqual(c.decode(read(151)[1][0]), late)
                    send(139)
                    self.assertEqual([c.decode(x)[1][0] for x in read(1265)[2]], [1])
                    self.assertEqual(c.decode(read(140)[7][0]), late)
                    self.assertEqual(read(150), dead)
            finally:
                for srv in servers:
                    srv.shutdown()
                    srv.server_close()

class AbyssRecovery(unittest.TestCase):
    def test_timer_repair_reopen_and_actual_death_packets(self):
        from save29 import Save
        from unittest.mock import patch
        now = 1797243362
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td, patch.object(endless.time, 'time', return_value=now) as clock:
            path = Path(td) / 'save.json'
            state = dict(uid=555, main=dict(level=80), avatars=[dict(id=113, star=5)])
            rt, _, _ = endless._ensure_runtime(state)
            rt.update(progress=14, max_progress=14)
            path.write_text(json.dumps(state), encoding='utf8')

            def call(fn, body=b''):
                return fn(Save(path), body, c, None)

            def hp():
                return c.decode(c.decode(call(endless.avatar_hp)[1])[2][0])

            team = c.field(1, 113)
            self.assertEqual(call(endless.begin, team)[2], 0)
            dead = team + c.field(2, 0) + c.field(3, 3447267610) + c.field(4, 0)
            body = c.field(1, 4) + c.field(3, dead)
            result = call(endless.end, body)
            self.assertEqual(result[2], 0)
            self.assertEqual(hp(), {1:[113], 2:[0], 3:[now+60], 4:[1], 5:[0]})
            clock.return_value += 59
            self.assertEqual(call(endless.end, body), result)
            self.assertEqual(call(endless.begin, team)[2], 1)
            self.assertEqual(hp()[3], [now+60])
            clock.return_value += 1
            self.assertEqual(hp()[2], [60])
            self.assertEqual(call(endless.begin, team)[2], 0)
            hurt = team + c.field(2, 55) + c.field(3, 735831370) + c.field(5, 35)
            self.assertEqual(call(endless.end, c.field(1, 4) + c.field(3, hurt))[2], 0)
            self.assertEqual(hp()[2], [55])
            clock.return_value += 125
            self.assertEqual(hp()[2], [75])
            self.assertEqual(hp()[3], [now+240])
            clock.return_value += 3600
            self.assertEqual(hp(), {1:[113], 2:[100], 3:[0], 4:[0], 5:[35]})

    def test_legacy_timers_and_full_hp_reset(self):
        now = 1797243362
        rt = dict(begin=1797192000, hp=[
            dict(avatar_id=i, hp_percent=h, is_die=False, next_recover_time=t)
            for i, (h,t) in enumerate([(0,3447267610), (55,735831370), (100,3447268010), (40,0)])])
        endless._tick_hp_recovery(rt, now)
        endless._tick_hp_recovery(rt, now+59)
        self.assertEqual([r['hp_percent'] for r in rt['hp']], [0,55,100,40])
        self.assertTrue(rt['hp'][0]['is_die'])
        self.assertEqual(rt['hp'][2]['next_recover_time'], 0)
        endless._tick_hp_recovery(rt, now+60)
        self.assertEqual([r['hp_percent'] for r in rt['hp']], [60,65,100,50])
