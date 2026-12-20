import json
import socket
import tempfile
import threading
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

from test_server29 import recv_packet
import frame29
import game29 as game
from modules29 import daily, missions_mail


ROOT = Path(__file__).resolve().parents[1]
SCRATCH = Path(__file__).resolve().parents[2] / 'build/bh3-2019-build/r41-sign'
C = game.CODEC


class SigninCapacityTests(unittest.TestCase):
    def setUp(self):
        SCRATCH.mkdir(parents=True, exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=SCRATCH)
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.path = self.root / 'save.json'
        self.save = game.Save(self.path)
        self.catalog = json.loads((ROOT / 'fixtures/p1_catalog.json').read_text(encoding='utf8'))
        self.real_business_date = daily.business_date
        self.day = self.enterContext(patch.object(daily, 'business_date', return_value=date(2026, 12, 14)))

    def claim(self):
        return daily.signin_claim(self.save, b'', C, self.catalog)

    def status(self):
        return daily.signin_status(self.save, b'', C, self.catalog)

    def test_catchup_display_tracks_reward_cutoff(self):
        for day in (15, 16, 31):
            self.day.return_value = date(2026, 12, day)
            for available in (1, 0):
                fields = game.decode(self.status()[1])
                self.assertEqual((fields[2], fields[3], fields[4]),
                                 ([available], [day], [daily.SIGNIN[12, day]]))
                self.assertEqual(self.claim()[2], 1 - available)
                self.assertEqual(self.save.reload()['signin_runtime']['count'], day)

    def material(self, ident):
        return next(x['num'] for x in self.save.reload()['materials'] if x['id'] == ident)

    def test_legacy_partial_claim_and_query_delivers_only_remaining(self):
        self.day.return_value = date(2026, 12, 9)
        self.save.data['signin_runtime'] = {'month': '2026-12', 'count': 8, 'last_day': '2026-12-08'}
        # Day 9 is a gold reward.
        self.save.data['main'].update(scoin=99_999_990)
        self.save.commit()
        reward = daily.reward_spec(daily.REWARDS[daily.SIGNIN[12, 9]])
        self.assertEqual(reward, {'scoin': 30000})
        cmd, body, rc = self.claim()
        self.assertEqual((cmd, rc, game.decode(game.decode(body)[2][0])), (124, 0, {2: [10]}))
        self.save = game.Save(self.path)
        self.assertEqual(self.save.data['signin_pending'], {'scoin': 29990})
        self.assertEqual(self.save.data['signin_runtime']['count'], 9)
        before = self.path.read_bytes()
        self.assertEqual(self.claim()[2], 1)
        self.assertEqual(game.decode(self.status()[1])[2], [0])
        self.assertEqual(self.path.read_bytes(), before)
        self.save.data['main']['scoin'] -= 100
        self.save.commit()
        self.status()
        self.assertEqual(self.save.data['signin_pending'], {'scoin': 29890})
        self.assertEqual(self.save.data['main']['scoin'], 100_000_000)
        self.save.data['main']['scoin'] -= 30_000
        self.save.commit()
        self.status()
        self.assertNotIn('signin_pending', self.save.reload())
        self.assertEqual(self.save.data['main']['scoin'], 99_999_890)
        before = self.path.read_bytes()
        self.status()
        self.assertEqual(self.path.read_bytes(), before)

    def test_fully_deferred_batch_and_month_rollover(self):
        reward = daily._merge_reward_specs(daily.reward_spec(daily.REWARDS[daily.SIGNIN[12, d]])
                                          for d in range(1, 15))
        self.save.data['main'].update(scoin=100_000_000, hcoin=0xffffffff)
        for item in reward['items']:
            if item['kind'] == 'material':
                cap = daily.presets_gm.ROWS['MaterialData'][item['id']]['quantityLimit']
                self.save.data['materials'].append({'id': item['id'], 'num': cap})
            else:
                aid = missions_mail.FRAGMENTS[item['id']]['avatar']
                self.save.data['avatars'].append({'id': aid, 'star': 0, 'fragment': 9999})
        self.save.commit()
        cmd, body, rc = self.claim()
        self.assertEqual((cmd, game.decode(body), rc), (124, {1: [0], 2: [b'']}, 0))
        self.assertEqual(self.save.reload()['signin_pending'], reward)
        self.day.return_value = date(2027, 1, 1)
        self.assertEqual(game.decode(self.status()[1])[2], [1])
        self.assertEqual(self.claim()[2], 0)
        self.assertEqual(self.save.reload()['signin_runtime']['month'], '2027-01')
        self.assertEqual(self.save.data['signin_pending']['scoin'], reward['scoin'])
        self.assertEqual(self.save.data['signin_pending']['items'][:len(reward['items'])], reward['items'])
        self.day.return_value = date(2026, 12, 31)
        self.assertEqual(game.decode(self.status()[1])[2], [0])
        self.assertEqual(self.claim()[2], 1)

    def test_equipment_remainder_keeps_level_and_requires_space(self):
        self.save.data['main']['equipment_size_limit'] = 3
        item = {'kind': 'weapon', 'id': 20002, 'count': 2, 'level': 10}
        with self.assertRaisesRegex(ValueError, 'equipment limit'):
            missions_mail.grant_reward(self.save.data, {'items': [item]}, self.catalog, C)
        wire = daily.apply_signin_reward(self.save.data, {'items': [item]}, self.catalog, C)
        self.assertEqual(game.decode(game.decode(wire)[7][0]), {1: [20002], 2: [10], 3: [1]})
        self.save.commit()
        self.assertEqual(self.save.reload()['signin_pending'], {'items': [{**item, 'count': 1}]})
        self.assertFalse(daily.retry_signin_pending(self.save, C, self.catalog))
        self.save.data['main']['equipment_size_limit'] = 4
        self.save.commit()
        self.assertTrue(daily.retry_signin_pending(self.save, C, self.catalog))
        self.assertEqual([w['level'] for w in self.save.reload()['weapons']], [1, 10, 10])
        self.assertNotIn('signin_pending', self.save.data)

    def test_write_failure_rolls_back_claim_and_delivery(self):
        self.save.data['main']['scoin'] = 100_000_000
        self.save.commit()
        before = self.path.read_bytes()
        with patch.object(self.save, 'commit', side_effect=OSError('test write failure')):
            with self.assertRaises(OSError):
                self.claim()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertNotIn('signin_runtime', self.save.data)
        self.assertEqual(self.claim()[2], 0)
        self.save.data['main']['scoin'] = 0
        self.save.commit()
        before = self.path.read_bytes()
        with patch.object(self.save, 'commit', side_effect=OSError('test write failure')):
            with self.assertRaises(OSError):
                self.status()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.save.data['signin_pending'], {'scoin': 60000})
        self.status()
        self.assertEqual(self.save.reload()['main']['scoin'], 60000)

    def test_tcp_query_and_relogin_deliver_once(self):
        self.save.data['materials'] = [{'id': 7091, 'num': 9999}]
        self.save.commit()
        http, tcp = game.start(self.root, self.path, 0, 0)
        # Let server_close join both handlers before TemporaryDirectory removes
        # their capture files. Windows rejects removal while a writer is open.
        tcp.daemon_threads = False
        self.addCleanup(http.server_close)
        self.addCleanup(tcp.server_close)
        worker = threading.Thread(target=tcp.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(tcp.shutdown)

        def request(conn, cmd, expected, body=b''):
            conn.sendall(frame29.pack(cmd, body))
            result = [recv_packet(conn) for _ in expected]
            self.assertEqual([packet['header']['cmd'] for packet in result], list(expected))
            self.assertTrue(all(packet['signature_status'] == 'VALID' for packet in result))
            return game.decode(bytes.fromhex(result[-1]['body_hex']))

        def login(conn):
            request(conn, 4, (5,), game.field(3, 'test-local-account'))
            self.assertEqual(request(conn, 6, (7,))[1], [0])

        def free_material_at(balance):
            state = self.save.reload()
            next(x for x in state['materials'] if x['id'] == 7091)['num'] = balance
            self.save.commit()

        with socket.create_connection(tcp.server_address, timeout=3) as conn:
            login(conn)
            self.assertEqual(request(conn, 121, (122,))[2], [1])
            with patch.object(tcp.context.save, 'commit', side_effect=OSError('test write failure')):
                self.assertEqual(request(conn, 123, (124,))[1], [1])
            self.assertEqual(request(conn, 123, (11, 25, 27, 122, 124))[1], [0])
            self.assertEqual(self.save.reload()['signin_pending']['items'][0]['count'], 40)
            free_material_at(9995)
            self.assertEqual(request(conn, 121, (11, 25, 27, 122))[2], [0])
            self.assertEqual(self.material(7091), 9999)
            self.assertEqual(self.save.data['signin_pending']['items'][0]['count'], 36)
        free_material_at(100)
        with socket.create_connection(tcp.server_address, timeout=3) as conn:
            login(conn)
            self.assertEqual(self.material(7091), 136)
            self.assertEqual(request(conn, 121, (122,))[2], [0])
            self.assertEqual(request(conn, 123, (124,))[1], [1])
        self.assertEqual(self.material(7091), 136)
        self.assertNotIn('signin_pending', self.save.data)

    def test_actual_four_am_month_boundary(self):
        self.day.side_effect = self.real_business_date
        boundary = datetime(2026, 12, 31, 20, tzinfo=timezone.utc).timestamp()
        with patch.object(daily.time, 'time', return_value=boundary - 1):
            self.assertEqual(self.claim()[2], 0)
            self.assertEqual(self.save.reload()['signin_runtime']['count'], 31)
        with patch.object(daily.time, 'time', return_value=boundary):
            self.assertEqual(game.decode(self.status()[1])[3], [1])
            self.assertEqual(self.claim()[2], 0)
            self.assertEqual(self.save.reload()['signin_runtime']['count'], 1)
            self.assertEqual(self.claim()[2], 1)
