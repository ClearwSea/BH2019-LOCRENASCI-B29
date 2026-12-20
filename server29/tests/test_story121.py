"""Step projection, old receipts and late story payouts on the production save."""
import unittest
from concurrent.futures import ThreadPoolExecutor

import test_story_missions as legacy
from modules29 import core_login, exboss, missions_mail, ow_endless, story_missions as sm
from game29 import CODEC as c, Save

F = c.field


class StoryHistory(unittest.TestCase):
    setUp = legacy.StoryMissionsTests.setUp
    snapshot = legacy.StoryMissionsTests.snapshot
    claim = legacy.StoryMissionsTests.claim

    def restart(self):
        self.save = Save(self.path)
        core_login.main_data(self.save, b'', c)
        return self.save.reload()

    def setup_group(self, sid, level=80):
        s = self.save.reload()
        s['main']['level'] = level
        s['mission_claims'] = [r['id'] for step in sm.STEPS if step['id'] < sid for r in step['missions']]
        return s

    def mail(self, mid):
        row, = [m for m in self.save.reload()['mail_list'] if m.get('story_mid') == mid]
        return F(1, missions_mail._mail_key(row, c))

    def take(self, body):
        return missions_mail.mail_claim(self.save, body, c, self.catalog)[2]

    def test_early_scores_and_equipment_survive_gate_and_reset(self):
        s = self.setup_group(1, 40)
        s['weapons'].append(dict(id=20084, unique_id=3, level=15, exp=0))
        s['avatars'].append(dict(id=301, star=1, level=15, weapon_unique_id=3))
        s['exboss_runtime'] = dict(bosses={'1': dict(score=2000), '2': dict(score=4200)})
        s['openworld'] = dict(mecha_defense=dict(last_rating=2))
        group = next(i for i, g in ow_endless.GROUPS_BY_LEVEL.items() if g['groupHardLevel'] == 5)
        s['ow_endless_runtime'] = dict(last_reward=dict(group_level=group, progress_or_score=10))
        self.save.commit()
        for mid in (95321, 95322, 95466, 95478, 95536, 95570):
            self.assertNotIn(mid, self.snapshot()[0])
            self.assertEqual(self.claim(mid)[2], 3)
        s = self.save.reload()
        s['weapons'].pop()
        s['avatars'][-1].pop('weapon_unique_id')
        s['exboss_runtime'] = dict(bosses={'1': dict(score=2000)})
        s['openworld'] = {}
        s['ow_endless_runtime'] = {}
        self.save.commit()
        s = self.restart()
        self.assertEqual(s['story_arena_best'], 6200)
        self.assertTrue({95321, 95322, 95466, 95478, 95536, 95570} <= set(s['story_earned']))
        self.assertNotIn(95545, s['story_earned'])
        self.setup_group(95, 58)
        self.save.commit()
        self.assertEqual(self.snapshot()[0][95478], (3, 6000))
        self.assertEqual(self.claim(95478)[2], 0)
        self.assertNotIn(95478, self.restart()['story_earned'])

    def test_skipped_is_not_finished_and_does_not_rewind(self):
        s = self.setup_group(4, 20)
        self.save.commit()
        before = self.snapshot()[1]
        self.assertNotIn(4, before[3])
        self.assertGreater(before[2][0], 4)
        sm.record_event(self.save.reload(), 331)
        self.save.commit()
        s = self.restart()
        self.assertEqual(self.snapshot()[1], before)
        self.assertNotIn(95307, self.snapshot()[0])
        self.assertEqual(self.claim(95307)[2], 3)
        key = self.mail(95307)
        self.assertEqual(len(c.decode(missions_mail.mail_data(self.save, b'', c, self.catalog)[1])[2]), 1)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(self.take, [key, key])), [0, 1])
        self.assertEqual(self.restart()['main']['scoin'], s['main']['scoin'] + 10000)
        self.assertEqual(self.snapshot()[0][95307], (5, 1))
        self.assertEqual(self.snapshot()[1], before)
        self.assertNotIn(2, c.decode(missions_mail.mail_data(self.save, b'', c, self.catalog)[1]))
        self.assertEqual(self.take(key), 1)

    def test_entire_chain_done_and_late_gear_full_bag(self):
        s = self.setup_group(132)
        s['mission_claims'].remove(95306)
        s['main'].pop('auto_equipment_limit', None)
        s['main']['equipment_size_limit'] = len(s['weapons']) + len(s['stigmata'])
        self.save.commit()
        self.assertNotIn(2, self.snapshot()[1])
        self.assertEqual(len(self.snapshot()[1][3]), 130)
        s = self.save.reload()
        s['stages'] = [dict(id=10115, progress=1)]
        self.save.commit()
        key = self.mail(95306)
        raw = self.path.read_bytes()
        self.assertEqual(self.take(key), 1)
        self.assertEqual(self.path.read_bytes(), raw)
        self.save.reload()['main']['equipment_size_limit'] += 1
        self.save.commit()
        self.assertEqual(self.take(key), 0)
        s = self.restart()
        self.assertEqual(s['mission_claims'].count(95306), 1)
        self.assertEqual(s['mission_gear_delivered'].count(95306), 1)
        self.assertEqual(sum(w['id'] == 20019 for w in s['weapons']), 1)
        self.assertEqual(len(self.snapshot()[1][3]), 131)
        self.assertNotIn(2, self.snapshot()[1])

    def test_gold_cap_batch_and_restart(self):
        s = self.setup_group(7, 20)
        s['mission_claims'].remove(95307)
        s['mission_claims'].remove(95310)
        s['main']['scoin'] = 100000000
        s['avatars'].append(dict(id=301, star=1, level=13))
        sm.record_event(s, 331)
        self.save.commit()
        key = self.mail(95307) + self.mail(95310)
        before = self.path.read_bytes()
        self.assertEqual(self.take(key), 1)
        self.assertEqual(self.path.read_bytes(), before)
        self.restart()
        self.save.reload()['main']['scoin'] -= 13000
        self.save.commit()
        self.assertEqual(self.take(key), 0)
        self.assertEqual(self.restart()['main']['scoin'], 100000000)
        self.assertEqual(self.take(key), 1)
        self.assertEqual(len(self.save.data['mail_list']), 2)

    def test_legacy_evidence_is_a_floor_and_does_not_stack(self):
        s = self.setup_group(1, 45)
        reward = next(r for r in exboss.SCORE_REWARDS if r['score'] >= 2400)
        s['exboss_runtime'] = dict(rank_id=reward['configId'], claimed_score_rewards=[reward['ID']], bosses={})
        s['openworld'] = dict(maps={'2': dict(active_quests=[
            dict(id=i, status=status) for i, status in
            [(3101, 3), (3101, 3), (3102, 2), (3103, 1), (1000, 3)]])})
        sm.record_event(s, 266, 2)
        self.save.commit()
        for _ in range(2):
            s = self.restart()
            self.assertEqual(s['story_mission_events']['266:2'], 2)
            self.assertEqual(s['story_arena_best'], reward['score'])
            self.assertNotIn(95537, s.get('story_earned', []))
            self.assertEqual(self.claim(95466)[2], 3)

    def test_future_receipt_does_not_unlock_past_mandatory_gate(self):
        state = self.setup_group(22)
        state['mission_claims'].append(95592)
        self.save.commit()
        rows, step = self.snapshot()
        self.assertEqual(step[2], [22])
        self.assertEqual(step[3], list(range(1, 22)) + [131])
        self.assertEqual(rows[95592], (5, 3))
        self.assertNotIn(95591, rows)
        self.assertEqual(self.claim(95591)[2], 3)
        self.assertEqual(self.claim(95592)[2], 3)

    def test_tcp_late_level_reward_refreshes_inbox_and_missions(self):
        import socket
        import threading
        import frame29
        import game29
        from test_server29 import CAPTURE, recv_packet
        from modules29 import onboarding, shop_supply

        s = self.setup_group(7, 20)
        s['mission_claims'].remove(95308)
        onboarding.recruit(s, shop_supply.AVATARS[60201])
        s['materials'].append(dict(id=1006, num=50))
        self.save.commit()
        http, tcp = game29.start(self.path.parent, self.path, 0, 0)
        thread = threading.Thread(target=tcp.serve_forever, daemon=True)
        thread.start()
        try:
            with socket.create_connection(tcp.server_address, timeout=5) as sock:
                def read(op):
                    packet = recv_packet(sock)
                    self.assertEqual(packet['header']['cmd'], op)
                    return c.decode(bytes.fromhex(packet['body_hex']))

                sock.sendall(CAPTURE.read_bytes()[:388])
                recv_packet(sock)
                sock.sendall(frame29.pack(6, b''))
                recv_packet(sock)
                sock.sendall(frame29.pack(112, b''))
                step = c.decode(read(113)[11][0])
                self.assertEqual(step[2], [7])
                sock.sendall(frame29.pack(84, b''))
                self.assertNotIn(2, read(85))
                sock.sendall(frame29.pack(35, F(1, 201) + F(2, 1006) + F(3, 50)))
                for op in (11, 25, 27, 36):
                    read(op)
                self.assertEqual(c.decode(read(113)[11][0])[2], [7])
                mail = c.decode(read(85)[2][0])
                key = F(1, F(1, mail[1][0]) + F(2, mail[2][0]))
                sock.sendall(frame29.pack(86, key))
                for op in (11, 25, 27, 87):
                    read(op)
                snapshot = read(113)
                self.assertEqual(c.decode(snapshot[11][0])[2], [7])
                self.assertIn(4, c.decode(snapshot[11][0])[3])
                self.assertEqual(read(85), {1: [0], 3: [1]})
                sock.sendall(frame29.pack(86, key))
                self.assertEqual(read(87)[1], [1])
                sock.sendall(frame29.pack(114, F(1, 95308)))
                self.assertEqual(read(115)[1], [3])
        finally:
            tcp.shutdown()
            tcp.server_close()
            http.server_close()
            thread.join()
        self.assertEqual(self.restart()['mission_claims'].count(95308), 1)

