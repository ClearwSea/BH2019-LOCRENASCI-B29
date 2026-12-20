import copy
import json
import unittest
from types import SimpleNamespace

import game29 as c
from modules29 import core_login, init_compat


class EntryWireTests(unittest.TestCase):
    def test_main_stage_saved_fields(self):
        row = {'id': 10101, 'progress': 1, 'enter_times': 3,
               'challenge_index_list': [0, 2], 'max_score': 70}
        before = copy.deepcopy(row)
        save = SimpleNamespace(reload=lambda: {'main': {'level': 2}, 'stages': [row]})
        cmd, payload, rc = core_login.stage_data(save, c.field(1, 10101), c)
        stage = c.decode(c.decode(payload)[2][0])
        self.assertEqual((cmd, rc), (42, 0))
        self.assertEqual(stage, {1: [10101], 2: [1], 3: [3], 5: [0, 2], 10: [70]})
        self.assertEqual(row, before)

    def test_extra_story_and_daily_nonempty(self):
        examples = [
            (125, 'weekday_activities', [{'activity_id': 1001, 'enter_times': 2,
              'begin_time': 1, 'end_time': 2, 'stage_id_list': [101101]}], 126),
            (231, 'extra_story_chapters', [{'chapter_id': 101, 'min_player_level': 24,
              'area_list': [{'area_id': 2401, 'act_list': [{'act_id': 40401}]}]}], 232),
        ]
        for cmd, key, rows, expected in examples:
            with self.subTest(cmd=cmd):
                state = {'local_snapshots': {key: rows}}
                before = copy.deepcopy(state)
                notes = []
                result = init_compat.dispatch(cmd, SimpleNamespace(reload=lambda: state), b'', c,
                                              notes.append, {})
                self.assertEqual((result[0], result[2]), (expected, 0))
                nested = c.decode(c.decode(result[1])[2][0])
                self.assertEqual(nested[1], [rows[0].get('activity_id', rows[0].get('chapter_id'))])
                if cmd == 231:
                    self.assertEqual(c.decode(c.decode(nested[3][0])[2][0])[1], [40401])
                self.assertEqual(state, before)
                self.assertEqual(notes, [])

    def test_abyss_dirac_and_battlefield_snapshots(self):
        examples = [(139, 140, 'endless_data', {'group_level': 2, 'begin_time': 50}, 3),
                    (1251, 1252, 'openworld_endless_data', {'group_level': 2, 'begin_time': 50}, 4),
                    (608, 609, 'ex_boss_schedule', {'begin_time': 50, 'end_time': 70, 'min_level': 38, 'image_path': ''}, 2),
                    (610, 611, 'ex_boss_info', {'boss_info': {'enter_times': 2, 'schedule_id': 1, 'rank_id': 1}}, 2)]
        for cmd, rsp, key, row, tag in examples:
            with self.subTest(cmd=cmd):
                state = {'local_snapshots': {key: row}}
                original = copy.deepcopy(state)
                notes = []
                result = init_compat.dispatch(cmd, SimpleNamespace(reload=lambda: state), b'', c,
                                              notes.append, {})
                self.assertEqual((result[0], result[2]), (rsp, 0))
                decoded = c.decode(result[1])
                self.assertIn(tag, decoded)
                if cmd == 610:
                    self.assertEqual(c.decode(decoded[tag][0])[1], [2])
                self.assertEqual(original, state)
                self.assertEqual(notes, [])

    def test_unknown_or_missing_snapshot_does_not_succeed(self):
        for cmd, key in [(139, 'endless_data'), (1251, 'openworld_endless_data'),
                         (608, 'ex_boss_schedule'), (610, 'ex_boss_info')]:
            for snap in ({}, {key: {'invented': 1}}):
                notes = []
                result = init_compat.dispatch(cmd,
                    SimpleNamespace(reload=lambda: {'local_snapshots': snap}), b'', c, notes.append, {})
                code = {139: 1, 1251: 3, 608: 1, 610: 1}[cmd] if not snap else 1
                self.assertEqual((result[0], c.decode(result[1]), result[2]),
                                 (cmd + 1, {1: [code]}, code))
                self.assertTrue(notes)
        state = {'local_snapshots': {'ex_boss_schedule': {'begin_time': 1}}}
        result = init_compat.dispatch(610, SimpleNamespace(reload=lambda: state), b'', c, lambda _: None, {})
        self.assertEqual((result[0], result[2]), (611, 1))

    def test_level_request_must_match_snapshot(self):
        state = {'local_snapshots': {'endless_data': {'_request_level': 50, 'group_level': 2}}}
        save = SimpleNamespace(reload=lambda: state)
        notes = []
        self.assertEqual(init_compat.dispatch(139, save, c.field(1, 51), c, notes.append, {})[2], 1)
        self.assertEqual(init_compat.dispatch(139, save, c.field(1, 50), c, notes.append, {})[0], 140)


class EntrySocketTests(unittest.TestCase):
    def test_saved_entry_responses_do_not_write_save(self):
        import json
        import socket
        import tempfile
        import threading
        from pathlib import Path
        import frame29
        import server29
        from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet

        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            path = root / 'save.json'
            state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
            snapshots = state['local_snapshots']
            snapshots['weekday_activities'] = [{'activity_id': 1001, 'enter_times': 0,
                'begin_time': 1, 'end_time': 2, 'stage_id_list': [101101]}]
            snapshots['extra_story_chapters'] = [{'chapter_id': 101, 'min_player_level': 24,
                'area_list': [{'area_id': 2401, 'act_list': [{'act_id': 40401}]}]}]
            snapshots['endless_data'] = {'group_level': 2}
            snapshots['openworld_endless_data'] = {'group_level': 3}
            snapshots['ex_boss_schedule'] = {'begin_time': 10, 'end_time': 20, 'min_level': 38, 'image_path': ''}
            snapshots['ex_boss_info'] = {'boss_info': {'enter_times': 1, 'schedule_id': 1, 'rank_id': 1}}
            path.write_text(json.dumps(state), encoding='utf8')
            before = path.read_bytes()
            http, tcp = server29.start(root, path, 0, 0)
            threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (http, tcp)]
            for thread in threads:
                thread.start()
            try:
                with socket.create_connection(tcp.server_address, timeout=2) as conn:
                    conn.settimeout(2)
                    for packet in (CAPTURE.read_bytes()[:388], frame29.pack(6, b'')):
                        conn.sendall(packet)
                        recv_packet(conn)
                    for req, rsp in [(41, 42), (125, 126), (231, 232), (139, 140),
                                     (1251, 1252), (608, 609), (610, 611)]:
                        body = c.field(1, 0) if req == 41 else b''
                        conn.sendall(frame29.pack(req, body))
                        packet = recv_packet(conn)
                        self.assertEqual(packet['header']['cmd'], rsp)
                        decoded = c.decode(bytes.fromhex(packet['body_hex']))
                        self.assertEqual(decoded[1], [0])
                        if req == 41:
                            projected = [c.decode(x) for x in decoded[2]]
                            self.assertIn({1: [214601], 2: [0]}, projected)
            finally:
                for server in (http, tcp):
                    server.shutdown()
                    server.server_close()
                for thread in threads:
                    thread.join()
            self.assertEqual(path.read_bytes(), before)

class WorldMapEvidenceTests(unittest.TestCase):
    def test_five_entry_schedules_are_table_sourced(self):
        from datetime import datetime, timezone
        from unittest.mock import patch
        from modules29 import battle_stage
        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 12, 12, tzinfo=timezone.utc)
        with patch('datetime.datetime', FixedDateTime):
            rsp, payload, rc = battle_stage.world_map(None, b'', c, {})
        rows = [c.decode(row) for row in c.decode(payload)[2]]
        self.assertEqual((rsp, rc), (1114, 0))
        self.assertEqual({row[1][0] for row in rows}, {1, 2, 3, 5, 7, 8, 9, 2042})
        self.assertTrue(all(row[2][0] < row[3][0] for row in rows))

class MissingEntrySocketTests(unittest.TestCase):
    def test_real_fixture_live_modes_without_saved_snapshots(self):
        import shutil
        import socket
        import tempfile
        import threading
        from pathlib import Path
        import frame29
        import server29
        from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            path = root / 'save.json'
            shutil.copyfile(FIXTURES / 'save_v29_lv80.json', path)
            # Complete the one-time legacy recovery migration before the mode snapshot.
            from save29 import Save
            from modules29 import core_login
            import game29
            core_login.main_data(Save(path), b'', game29.CODEC)
            before = path.read_bytes()
            http, tcp = server29.start(root, path, 0, 0)
            threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (http, tcp)]
            for t in threads: t.start()
            try:
                with socket.create_connection(tcp.server_address, timeout=2) as conn:
                    conn.settimeout(2)
                    for packet in (CAPTURE.read_bytes()[:388], frame29.pack(6, b'')):
                        conn.sendall(packet)
                        recv_packet(conn)
                    for req, rsp, code in ((608, 609, 0), (610, 611, 0), (627, 628, 0),
                                           (1264, 1265, 0), (139, 140, 0), (1251, 1252, 0),
                                           (125, 126, 0), (231, 232, 0), (233, 234, 0), (602, 603, 0)):
                        request_body = c.field(1, 102) if req == 602 else c.field(1, 103) if req == 627 else c.field(1, 101) if req == 233 else b''
                        if req == 139:
                            # Real challenge-menu prefetch is paired; a standalone request selects.
                            conn.sendall(frame29.pack(139, b'') + frame29.pack(1251, b''))
                        elif req != 1251:
                            conn.sendall(frame29.pack(req, request_body))
                        packet = recv_packet(conn)
                        self.assertEqual(packet['header']['cmd'], rsp)
                        result = c.decode(bytes.fromhex(packet['body_hex']))
                        self.assertEqual(result[1], [code])
                        if req == 608:
                            self.assertEqual(result[4], [38])
                            self.assertIn(5, result)
                        if req == 610:
                            info = c.decode(result[2][0])
                            self.assertEqual(info[3], [103])
                            self.assertEqual(len(info[4]), 3)
                            self.assertTrue(all(c.decode(boss)[6] == [0] for boss in info[4]))
                            self.assertEqual(info[5], [0])
                        if req == 627:
                            rank = c.decode(result[2][0])
                            self.assertEqual((rank[2], rank[4]), ([0], [0]))
                            self.assertNotIn(1, [c.decode(row)[1][0] for row in rank[3]])
                        if req == 139:
                            self.assertEqual(len(result[7]), 20)
                            self.assertEqual(c.decode(result[7][0])[1], [1])
                            self.assertEqual(c.decode(result[7][0])[2], [0])
                        if req == 1264:
                            self.assertEqual(result[3], [1])
                            self.assertEqual(c.decode(result[2][0])[1], [1])
                        if req in (125, 231):
                            self.assertTrue(result.get(2))
                        if req == 231:
                            self.assertEqual(len(result[2]), 23)
                            self.assertEqual(result[4], [1, 2])
                        if req == 602:
                            self.assertEqual(result[5], [102])
                            self.assertEqual(result[2], [0])
                            self.assertNotIn(4, result)
            finally:
                for server in (http, tcp):
                    server.shutdown()
                    server.server_close()
                for t in threads: t.join()
            after = json.loads(path.read_bytes())
            original = json.loads(before)
            for row in original['stages']:
                if 10101 <= row['id'] <= 10115 and row.get('progress') == 1:
                    row['is_done'] = True
            self.assertEqual(after.pop('endless_runtime')['progress'], 0)
            self.assertEqual(after.pop('ow_endless_runtime')['score'], 0)
            if 'exboss_runtime' in after:
                self.assertEqual(after.pop('exboss_runtime')['enter_times'], 0)
            self.assertEqual(after, original)


class LocalModeProjectionTests(unittest.TestCase):
    def test_story_stage_wildcard_and_predecessors_preserve_saved_state(self):
        import json
        from test_server29 import FIXTURES
        state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
        original = copy.deepcopy(state)
        save = SimpleNamespace(reload=lambda: state)
        rsp, raw, rc = core_login.stage_data(save, c.field(1, 0), c)
        rows = [c.decode(x) for x in c.decode(raw)[2]]
        first = next(r for r in rows if r[1] == [214601])
        self.assertEqual((rsp, rc, first), (42, 0, {1: [214601], 2: [0]}))
        self.assertNotIn([10401], [r[1] for r in rows])
        self.assertEqual(state, original)
        state['stages'].append({'id': 214601, 'progress': 1})
        raw = core_login.stage_data(save, c.field(1, 0), c)[1]
        rows = [c.decode(x) for x in c.decode(raw)[2]]
        self.assertEqual([r[2] for r in rows if r[1] == [214601]], [[1]])
        self.assertEqual([r[2] for r in rows if r[1] == [214602]], [[0]])
        state['stages'][0]['progress'] = 0
        self.assertNotIn([214602], [c.decode(x)[1] for x in c.decode(core_login.stage_data(save, c.field(1, 0), c)[1])[2]])

    def test_activity_query_uses_29_table_and_never_changes_save(self):
        state = {'main': {'level': 80}, 'local_snapshots': {}}
        before = copy.deepcopy(state)
        save = SimpleNamespace(reload=lambda: state)
        rsp, payload, rc = init_compat.dispatch(233, save, c.field(1, 101), c, lambda _: None, {})
        self.assertEqual((rsp, c.decode(payload), rc), (234, {1: [0]}, 0))
        # CN 2.9 ExtraStoryAct has no actType=4 rows.
        self.assertFalse(any(r['actType'] == 4 for r in __import__('modules29.local_modes', fromlist=['DATA']).DATA['acts']))
        self.assertEqual(init_compat.dispatch(233, save, c.field(1, 99999), c, lambda _: None, {})[2], 2)
        self.assertEqual(state, before)

    def test_saved_chapter_keys_override_archive_projection(self):
        state = {'main': {'level': 80}, 'local_snapshots': {'extra_story_chapter_keys': [2]}}
        before = copy.deepcopy(state)
        save = SimpleNamespace(reload=lambda: state)
        rsp, payload, rc = init_compat.dispatch(231, save, b'', c, lambda _: None, {})
        self.assertEqual((rsp, rc), (232, 0))
        self.assertEqual(c.decode(payload)[4], [2])
        self.assertEqual(state, before)

    def test_challenge_unselected_from_29_tables_and_saved_snapshot(self):
        state = {'main': {'level': 80}, 'local_snapshots': {}}
        before = copy.deepcopy(state)
        save = SimpleNamespace(reload=lambda: state)
        for chapter in (102, 104, 106, 108, 110, 112):
            rsp, body, rc = init_compat.dispatch(602, save, c.field(1, chapter), c, lambda _: None, {})
            self.assertEqual((rsp, rc), (603, 0))
            self.assertEqual(c.decode(body), {1: [0], 2: [0], 3: [0], 5: [chapter]})
        self.assertEqual(state, before)
        state['local_snapshots']['extra_story_challenge_modes'] = {'112': {'choose_difficulty': 1}}
        self.assertEqual(c.decode(init_compat.dispatch(602, save, c.field(1, 112), c, lambda _: None, {})[1])[2], [1])
        # A partial archive only describes its own chapter.
        rsp, body, rc = init_compat.dispatch(602, save, c.field(1, 102), c, lambda _: None, {})
        self.assertEqual((rsp, rc, c.decode(body)), (603, 0, {1: [0], 2: [0], 3: [0], 5: [102]}))
        state['local_snapshots'] = {}
        state['extra_story_challenge_runtime'] = {'112': {}}
        self.assertEqual(init_compat.dispatch(602, save, c.field(1, 112), c, lambda _: None, {})[2], 1)

    def test_unparticipated_boss_rank_has_no_invented_score(self):
        state = {'uid': 1, 'main': {'level': 80, 'nickname': 'Local'}, 'local_snapshots': {}}
        result = init_compat.dispatch(627, SimpleNamespace(reload=lambda: state),
                                      c.field(1, 103), c, lambda _: None, {})
        self.assertEqual((result[0], result[2]), (628, 0))
        outer = c.decode(result[1])
        rank = c.decode(outer[2][0])
        self.assertEqual((outer[3], rank[2], rank[4]), ([103], [0], [0]))
        self.assertNotIn(1, [c.decode(row)[1][0] for row in rank[3]])
        self.assertEqual(len(rank[3]), 19)  # 19 local rivals, no captain before participation
        self.assertEqual(len({c.decode(r)[1][0] for r in rank[3]}), 19)
        state['exboss_runtime'] = {'score': 10}
        self.assertEqual(init_compat.dispatch(627, SimpleNamespace(reload=lambda: state),
                         c.field(1, 103), c, lambda _: None, {})[2], 1)

    def test_weekday_real_ids_business_boundary_and_saved_counts(self):
        from datetime import datetime
        from modules29 import local_modes
        state = {'main': {'level': 80}, 'weekday_training': {'day': '2026-12-07',
                 'wins': {'1001': 1}, 'exchanges': {}, 'opened': {}}}
        before = copy.deepcopy(state)
        rows = local_modes.weekday(state, datetime(2026, 12, 8, 3, 59, tzinfo=local_modes.ZONE))
        by_id = {x['activity_id']: x for x in rows}
        self.assertIn(1001, by_id)
        self.assertEqual(by_id[1001]['enter_times'], 1)
        self.assertEqual(by_id[1001]['stage_id_list'], [101101,101102,101103,101104])
        next_rows = local_modes.weekday(state, datetime(2026, 12, 8, 4, 0, tzinfo=local_modes.ZONE))
        self.assertIn(1002, {x['activity_id'] for x in next_rows})
        self.assertNotIn(1001, {x['activity_id'] for x in next_rows})
        self.assertEqual(state, before)

    def test_story_projection_preserves_table_relationships_and_level(self):
        from datetime import datetime
        from modules29 import local_modes, entry_snapshots
        state = {'main': {'level': 80}}
        rows = local_modes.story(state, datetime(2026, 12, 12, 12, tzinfo=local_modes.ZONE))
        self.assertEqual(len(rows), 23)
        self.assertTrue(any(r['area_list'] for r in rows))
        encoded = c.decode(entry_snapshots.extra_story(rows, c, local_modes.story_keys(rows)))
        self.assertEqual(encoded[1], [0])
        self.assertEqual(encoded[4], [1, 2])
        for row in rows:
            for area in row['area_list']:
                for act in area['act_list']:
                    self.assertEqual((act['begin_time'], act['end_time']),
                                     (area['begin_time'], area['end_time']))
        self.assertEqual(local_modes.story({'main': {'level': 2}}), [])
        self.assertEqual(state, {'main': {'level': 80}})

    def test_weekly_exboss_policy_and_original_snapshots(self):
        from datetime import datetime
        from modules29 import local_modes
        state = {'main': {'level': 80}}
        before = copy.deepcopy(state)
        start, info = local_modes.exboss(state, datetime(2026, 12, 12, 12, tzinfo=local_modes.ZONE))
        self.assertEqual(datetime.fromtimestamp(start['begin_time'], local_modes.ZONE).weekday(), 1)
        self.assertEqual(datetime.fromtimestamp(start['end_time'], local_modes.ZONE).hour, 2)
        self.assertEqual(info['boss_info']['rank_id'], 103)
        self.assertTrue(all(row['score'] == 0 for row in info['boss_info']['boss_id_list']))
        self.assertEqual(info['boss_info']['now_schedule_id'], 0)
        self.assertEqual(state, before)

class MissingEndlessSeedTests(unittest.TestCase):
    def test_existing_progress_status_is_returned_without_unsolicited_snapshot(self):
        import json, socket, tempfile, threading
        from pathlib import Path
        import frame29, server29
        from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            path = root / 'save.json'
            state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
            state['endless_runtime'] = {'progress': 2}
            state['local_snapshots']['endless_status'] = {'select_endless_type': 1}
            path.write_text(json.dumps(state), encoding='utf8')
            before = path.read_bytes()
            http, tcp = server29.start(root, path, 0, 0)
            threads = [threading.Thread(target=x.serve_forever, daemon=True) for x in (http, tcp)]
            for t in threads: t.start()
            try:
                with socket.create_connection(tcp.server_address, timeout=2) as conn:
                    conn.settimeout(2)
                    for packet in (CAPTURE.read_bytes()[:388], frame29.pack(6, b'')):
                        conn.sendall(packet)
                        recv_packet(conn)
                    conn.sendall(frame29.pack(1264, b''))
                    packet = recv_packet(conn)
                    self.assertEqual(packet['header']['cmd'], 1265)
                    self.assertEqual(c.decode(bytes.fromhex(packet['body_hex'])), {1: [0], 3: [1]})
            finally:
                for server in (http, tcp):
                    server.shutdown()
                    server.server_close()
                for t in threads: t.join()
            self.assertEqual(path.read_bytes(), before)

class EndlessReadOnlyOrderingTests(unittest.TestCase):
    def test_dual_status_then_requested_data_has_no_unsolicited_140(self):
        import shutil
        import socket
        import tempfile
        import threading
        from pathlib import Path
        import frame29, server29
        from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
        with tempfile.TemporaryDirectory(dir=SCRATCH) as td:
            root = Path(td)
            path = root / 'save.json'
            shutil.copyfile(FIXTURES / 'save_v29_lv80.json', path)
            # Complete the one-time legacy recovery migration before the mode snapshot.
            from save29 import Save
            from modules29 import core_login
            import game29
            core_login.main_data(Save(path), b'', game29.CODEC)
            before = path.read_bytes()
            http, tcp = server29.start(root, path, 0, 0)
            threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (http, tcp)]
            for thread in threads:
                thread.start()
            try:
                with socket.create_connection(tcp.server_address, timeout=2) as conn:
                    conn.settimeout(2)
                    for raw, expected in ((CAPTURE.read_bytes()[:388], 5), (frame29.pack(6, b''), 7)):
                        conn.sendall(raw)
                        self.assertEqual(recv_packet(conn)['header']['cmd'], expected)
                    conn.sendall(frame29.pack(1264, b''))
                    status = recv_packet(conn)
                    self.assertEqual(status['header']['cmd'], 1265)
                    status_body = c.decode(bytes.fromhex(status['body_hex']))
                    self.assertEqual(status_body[1], [0])
                    normal = [c.decode(row) for row in status_body[2]]
                    self.assertEqual([row[1][0] for row in normal], [1, 2])
                    self.assertEqual((normal[0][1], normal[0][5]), ([1], [1]))
                    conn.settimeout(0.2)
                    with self.assertRaises(socket.timeout):
                        conn.recv(1)
                    conn.settimeout(2)
                    for attempt in range(2):
                        conn.sendall(frame29.pack(139, b''))
                        if attempt == 0:
                            update = recv_packet(conn)
                            self.assertEqual(update['header']['cmd'], 1265)
                            entries = c.decode(bytes.fromhex(update['body_hex']))[2]
                            self.assertEqual([c.decode(row)[1][0] for row in entries], [1])
                        result = recv_packet(conn)
                        self.assertEqual(result['header']['cmd'], 140)
                        self.assertEqual(c.decode(bytes.fromhex(result['body_hex']))[1], [0])
            finally:
                for server in (http, tcp):
                    server.shutdown()
                    server.server_close()
                for thread in threads:
                    thread.join()
            after = json.loads(path.read_bytes())
            original = json.loads(before)
            for row in original['stages']:
                if 10101 <= row['id'] <= 10115 and row.get('progress') == 1:
                    row['is_done'] = True
            self.assertEqual(after.pop('endless_runtime')['progress'], 0)
            self.assertEqual(after.pop('ow_endless_runtime')['score'], 0)
            if 'exboss_runtime' in after:
                self.assertEqual(after.pop('exboss_runtime')['enter_times'], 0)
            self.assertEqual(after, original)


class EndlessExplicitSnapshotTests(unittest.TestCase):
    def test_explicit_sin_type_and_missing_field_are_projected_without_writes(self):
        import json, socket, tempfile, threading
        from pathlib import Path
        import frame29, server29
        from test_server29 import FIXTURES, SCRATCH, CAPTURE, recv_packet
        for value, matching in ((2, False), (None, False), (None, True)):
            with self.subTest(sin_type=value, matching=matching), tempfile.TemporaryDirectory(dir=SCRATCH) as td:
                root = Path(td)
                path = root / 'save.json'
                state = json.loads((FIXTURES / 'save_v29_lv80.json').read_text(encoding='utf8'))
                row = {'endless_type': 1, 'begin_time': 10, 'end_time': 20, 'close_time': 20}
                if value is not None:
                    row['sin_type'] = value
                state['local_snapshots']['endless_status'] = {'status_list': [row], 'select_endless_type': 1}
                if matching:
                    state['local_snapshots']['endless_data'] = {'begin_time': 10, 'end_time': 20, 'close_time': 20, 'sin_type': 3, 'group_level': 31}
                path.write_text(json.dumps(state), encoding='utf8')
                before = path.read_bytes()
                http, tcp = server29.start(root, path, 0, 0)
                threads = [threading.Thread(target=s.serve_forever, daemon=True) for s in (http, tcp)]
                for thread in threads:
                    thread.start()
                try:
                    with socket.create_connection(tcp.server_address, timeout=2) as conn:
                        conn.settimeout(2)
                        for raw, expected in ((CAPTURE.read_bytes()[:388], 5), (frame29.pack(6, b''), 7)):
                            conn.sendall(raw)
                            self.assertEqual(recv_packet(conn)['header']['cmd'], expected)
                        conn.sendall(frame29.pack(1264, b''))
                        packet = recv_packet(conn)
                        self.assertEqual(packet['header']['cmd'], 1265)
                        outer = c.decode(bytes.fromhex(packet['body_hex']))
                        self.assertEqual(outer[1], [0])
                        actual = c.decode(outer[2][0])
                        self.assertEqual(actual[1], [1])
                        self.assertEqual(actual[5], [3 if matching else 1 if value is None else value])
                        conn.settimeout(0.2)
                        with self.assertRaises(socket.timeout):
                            conn.recv(1)
                finally:
                    for server in (http, tcp):
                        server.shutdown()
                        server.server_close()
                    for thread in threads:
                        thread.join()
                self.assertEqual(path.read_bytes(), before)


class EndlessSnapshotProjectionTests(unittest.TestCase):
    def test_period_mode_and_response_only_projection(self):
        from modules29 import entry_snapshots
        from types import SimpleNamespace
        base = {'endless_type': 1, 'begin_time': 10, 'end_time': 20, 'close_time': 30}
        complete = {'begin_time': 10, 'end_time': 20, 'close_time': 30, 'sin_type': 2, 'group_level': 31}
        cases = [
            ('matching_period', base, complete, 2),
            ('different_begin', base, {**complete, 'begin_time': 11}, 1),
            ('different_end', base, {**complete, 'end_time': 21}, 1),
            ('different_close', base, {**complete, 'close_time': 31}, 1),
            ('missing_time', base, {k:v for k,v in complete.items() if k != 'close_time'}, 1),
            ('invalid_type', base, {**complete, 'sin_type': 0}, 1),
            ('unknown_type', base, {**complete, 'sin_type': 100}, 1),
            ('absent_data', base, None, 1),
            ('explicit_value', {**base, 'sin_type': 3}, complete, 3),
        ]
        for label, row, data, expected in cases:
            with self.subTest(label=label):
                snaps = {'endless_status': {'status_list': [row], 'select_endless_type': 1}}
                if data is not None:
                    snaps['endless_data'] = data
                state = {'local_snapshots': snaps}
                original = copy.deepcopy(state)
                save = SimpleNamespace(reload=lambda: state)
                cmd, payload, rc = entry_snapshots.gameplay_entry(1264, save, {}, c, lambda _: None)
                self.assertEqual((cmd, rc), (1265, 0))
                got = c.decode(c.decode(payload)[2][0])
                self.assertEqual(got[5], [expected])
                if data is not None:
                    result = entry_snapshots.gameplay_entry(139, save, {}, c, lambda _: None)
                    expected_140 = entry_snapshots._wire_message('GetEndlessDataRsp', {'retcode': 0, **data}, c)
                    self.assertEqual(result, (140, expected_140, 0))
                self.assertEqual(state, original)

    def test_other_mode_and_empty_list_are_not_filled(self):
        from modules29.entry_snapshots import _project_endless_status
        status = {'status_list': [{'endless_type': 2}, {'endless_type': 1, 'sin_type': 4}]}
        before = copy.deepcopy(status)
        result = _project_endless_status(status, {})
        self.assertNotIn('sin_type', result['status_list'][0])
        self.assertEqual(result['status_list'][1]['sin_type'], 4)
        self.assertEqual(status, before)
        self.assertEqual(_project_endless_status({'status_list': []}, {}), {'status_list': []})
