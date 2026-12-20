"""JP avatar acquisition, initial stat dependencies and post-unlock guide."""
import socket
import threading
import unittest

import test_story_missions as legacy
from test_server29 import CAPTURE, recv_packet
import frame29
import game29
from modules29 import core_login, onboarding, shop_supply

c = game29.CODEC
F = c.field


class Recruitment(unittest.TestCase):
    setUp = legacy.StoryMissionsTests.setUp

    def test_fragment_unlock_and_guide_on_wire(self):
        state = self.save.reload()
        state['avatars'].append(dict(id=102, star=0, fragment=65))
        self.save.commit()
        http, tcp = game29.start(self.path.parent, self.path, 0, 0)
        worker = threading.Thread(target=tcp.serve_forever, daemon=True)
        worker.start()
        try:
            with socket.create_connection(tcp.server_address, timeout=5) as sock:
                def read(cmd):
                    packet = recv_packet(sock)
                    self.assertEqual(packet['header']['cmd'], cmd)
                    return c.decode(bytes.fromhex(packet['body_hex']))

                sock.sendall(CAPTURE.read_bytes()[:388])
                recv_packet(sock)
                sock.sendall(frame29.pack(6, b''))
                read(7)
                sock.sendall(frame29.pack(127, b''))
                self.assertEqual(read(128)[2], [5002])
                self.assertEqual(self.save.reload()['finished_guides'], [])
                sock.sendall(frame29.pack(24, F(1, 0)))
                self.assertEqual(read(25)[3], [1])
                sock.sendall(frame29.pack(112, b''))
                read(113)
                sock.sendall(frame29.pack(29, F(1, 102)))
                read(11)
                weapons = {w[1][0]: w[2][0] for w in map(c.decode, read(27)[2])}
                avatar, = [a for a in map(c.decode, read(25)[2]) if a[1] == [102]]
                self.assertEqual((avatar[2], avatar[5], weapons[avatar[6][0]]), ([2], [35], 20001))
                self.assertEqual(read(30)[1], [0])
                read(113)
                for _ in range(2):
                    sock.sendall(frame29.pack(129, F(1, 5002) + F(2, 1)))
                    self.assertEqual(read(130), {1: [0], 2: [5002], 3: [1]})
                sock.sendall(frame29.pack(127, b''))
                self.assertEqual(read(128)[2], [5002])
                sock.sendall(frame29.pack(129, F(1, 5002) + F(1, 99999) + F(2, 1)))
                self.assertEqual(read(130)[1], [1])
                sock.sendall(frame29.pack(29, F(1, 102)))
                self.assertEqual(read(30)[1], [1])
        finally:
            tcp.shutdown()
            tcp.server_close()
            http.server_close()
            worker.join()
        save = game29.Save(self.path)
        self.assertEqual(save.data['finished_guides'].count(5002), 1)
        self.assertNotIn(5002, save.data.get('guide_reward_claimed', ()))
        self.assertEqual(len(save.data['weapons']), len(weapons))
        self.assertIn(avatar, list(map(c.decode, c.decode(core_login.avatar_data(save, F(1, 102), c)[1])[2])))

    def test_every_starter_weapon_resolves_before_avatar(self):
        for meta in shop_supply.AVATARS.values():
            if meta['avatar'] == 101:
                continue
            with self.subTest(avatar=meta['avatar']):
                state = self.save.reload()
                avatar = onboarding.recruit(state, meta)
                self.save.commit()
                packets = game29.recruitment_order((
                    core_login.avatar_data(self.save, F(1, avatar['id']), c),
                    core_login.equipment_data(self.save, game29.ALL_EQUIPMENT, c)))
                self.assertEqual([p[0] for p in packets], [27, 25])
                weapons = {w[1][0]: w[2][0] for w in map(c.decode, c.decode(packets[0][1])[2])}
                row = c.decode(c.decode(packets[1][1])[2][0])
                self.assertEqual(weapons[row[6][0]], meta['weapon'])
