"""B29 R135 regressions for the dual-client campaign failures."""
from copy import deepcopy
import json
from unittest.mock import patch

import frame29
from game29 import CODEC as c
from modules29 import battle_stage as battle, core_login, extra_story, gm_api29 as gm, newbie, presets_gm
from modules29 import resource_recovery
from test_battle132 import CampaignCase, fields, f, report
from test_gm_api29 import ASSETS
from test_home_wire import live_client, recv_packet
from test_story_missions import story_entry


class Weekend135(CampaignCase):
    def test_drop_display_preserves_real_items_and_empty_stages(self):
        rows = self.catalog['stage_drop_display']
        before = self.path.read_bytes()
        for offset in range(0, len(rows), 100):
            ids = list(rows)[offset:offset + 100]
            result = self.send(60, b''.join(f(1, sid) for sid in ids))
            self.assertEqual(len(result[2]), len(ids))
            for sid, payload in zip(ids, result[2]):
                shown = c.decode(payload)
                regular, first = rows[sid]
                valid = [item for item in first if item[0] > 0]
                self.assertEqual(shown[1], [sid])
                self.assertEqual(shown.get(2, []), [i for i in regular if i > 0])
                self.assertEqual(shown.get(3, []), [r[0] for r in valid])
                self.assertEqual([c.decode(x) for x in shown.get(10, [])],
                                 [{1: [i], 2: [level], 3: [num]} for i, level, num in valid])
        for sid in range(101601, 101605):
            self.assertEqual(c.decode(self.send(60, f(1, sid))[2][0]), {1: [sid]})
            self.assertEqual(battle._build_drop_plan(sid, True, self.catalog), [])
        rows[101601] = ([0, 1007, -1], [(0, 1, 1), (1004, 0, 2), (-1, 1, 1)])
        mixed = c.decode(self.send(60, f(1, 101601))[2][0])
        self.assertEqual((mixed[2], mixed[3]), ([1007], [1004]))
        self.assertEqual([c.decode(x) for x in mixed[10]], [{1: [1004], 2: [0], 3: [2]}])
        self.assertEqual([x['item_id'] for x in battle._build_drop_plan(101601, True, self.catalog)],
                         [1004, 1007])
        self.send(60, f(1, 101601) + f(1, 99999999), 2)
        self.assertEqual(self.path.read_bytes(), before)

    def test_eight_reports_retry_restart_and_reentry(self):
        self.save.data['gm_weekday_all_open'] = True
        self.save.commit()
        seed = self.path.read_bytes()
        for sid, amounts in enumerate(((42255, 51570), (56565, 59805), (73710, 62775), (92475, 80730)), 101601):
            with self.subTest(stage=sid):
                self.path.write_bytes(seed)
                start = self.restart()['main'].copy()
                for index, amount in enumerate(amounts, 1):
                    begin = self.begin(sid)
                    before = self.path.read_bytes()
                    for invalid in (amount + 1, amount + 45, 13500 * (sid - 101600) + 45 * 1161, 2**32):
                        self.send(45, report(begin, f(5, invalid)), 3)
                        self.assertEqual(self.path.read_bytes(), before)
                    req = report(begin, f(5, amount))
                    reply = self.send(45, req)
                    self.assertEqual(reply[5], [amount])
                    state = self.restart()
                    self.assertIsNone(state['stage_runtime']['active'])
                    self.assertEqual(state['main']['scoin'], start['scoin'] + sum(amounts[:index]))
                    cost = battle.stage_config(sid)['staminaCost']
                    self.assertEqual(state['main']['stamina'], start['stamina'] - cost * index)
                    self.assertEqual(state['weekday_training']['wins']['1301'], index)
                    before = self.path.read_bytes()
                    self.assertEqual(self.send(45, req), reply)
                    self.assertEqual(self.path.read_bytes(), before)

    def test_score_lattice_and_genuine_zero(self):
        # Independently enumerate the 50 objects, with and without the bonus.
        for sid in range(101601, 101605):
            row = battle.stage_config(sid)
            base = 13500 * (sid - 101600)
            possible = {factor * (small + 6 * medium + 20 * large)
                        for factor in (6, 9) for small in range(41)
                        for medium in range(9) for large in range(3)}
            actual = {p for p in range(-1, 1170) if battle._weekend_score_reward(row, base + 45 * p)}
            self.assertEqual(actual, possible)
            self.assertFalse(battle._weekend_score_reward(dict(row, activityId=1302), base + 45 * 768))
        state = self.save.data
        state['gm_weekday_all_open'] = True
        self.save.commit()
        amount = state['main']['scoin']
        for extra, status in ((f(5, 65340), 2), (f(5, 0) + f(10, 181), 1), (b'', 1)):
            self.assertEqual(self.send(45, report(self.begin(101601), extra, status))[5], [0])
            self.assertEqual(self.restart()['main']['scoin'], amount)
        self.assertEqual(self.save.data['weekday_training']['wins']['1301'], 2)


class Chronicles135(CampaignCase):
    def setUp(self):
        super().setUp()
        cat = extra_story.extra_catalog()
        self.lines = cat['lines']
        self.rows = list(cat['stages'].values())
        self.fixed = [row for row in self.rows if row.get('trial')]

    def stage_list(self):
        code, body, rc = core_login.stage_data(self.save, fields(0), c)
        self.assertEqual((code, rc), (42, 0))
        return {r[1][0]: r for r in map(c.decode, c.decode(body)[2])}

    def test_all_fixed_teams_in_regular_and_sample_slots(self):
        self.assertEqual(len(self.fixed), 32)
        self.assertEqual([r['levelId'] for r in self.fixed if len(r['trial']['avatarList']) == 2], [214606])
        self.assertFalse(any(r['isChallenge'] for r in self.fixed))
        seed = self.path.read_bytes()
        for row in self.fixed:
            sid = row['levelId']
            with self.subTest(stage=sid):
                self.path.write_bytes(seed)
                state = self.restart()
                state['stages'].extend(dict(id=i, progress=1) for i in row['preLevelID'])
                self.save.commit()
                samples = row['trial']['avatarList']
                suits = list(map(battle.trial_suit, samples))
                self.assertFalse(set(suits) & {a['id'] for a in state['avatars'] if a['star']})
                before = self.path.read_bytes()
                for team in (f(2, 101), f(2, suits[0]) * 2, f(5, 1281),
                             b''.join(f(5, x) for x in samples) + f(2, 101)):
                    self.send(43, f(1, sid) + team, 5)
                self.assertEqual(self.path.read_bytes(), before)
                start = self.begin(sid, *suits, *([0] * (3-len(suits))))
                active = self.restart()['stage_runtime']['active']
                self.assertEqual((active['avatar_ids'], active['trial_ids']), ([], samples))
                self.assertEqual(self.send(43, f(1, sid) + b''.join(f(5, i) for i in samples)), start)
                request = report(start, f(4, row['avatarExpReward']))
                settled = self.send(45, request)
                state = self.restart()
                self.assertFalse(set(suits) & {a['id'] for a in state['avatars'] if a.get('star')})
                self.assertTrue(self.stage(sid)['is_done'])
                before = self.path.read_bytes()
                self.assertEqual(self.send(45, request), settled)
                self.assertEqual(self.path.read_bytes(), before)

    def test_two_suits_wrong_sample_cross_stage_and_inflight_save(self):
        state = self.save.data
        state['stages'].extend(dict(id=sid, progress=1) for sid in (214605, 214803))
        self.save.commit()
        self.send(43, fields(214804) + f(5, 1218), 5)  # Both samples are 311.
        self.send(43, fields(214606, 502), 5)
        self.send(43, fields(214606, 502) + f(5, 1185), 5)
        begin = self.send(43, fields(214606, 501) + f(5, 1186))
        self.assertEqual(self.begin(214606, 502, 501, 0), begin)
        old = json.loads(self.path.read_bytes())
        old['stage_runtime']['active'].update(avatar_ids=[502, 501], trial_ids=[])
        self.path.write_text(json.dumps(old), encoding='utf8')
        active = self.restart()['stage_runtime']['active']
        self.assertEqual((active['avatar_ids'], active['trial_ids']), ([], [1186, 1189]))
        self.assertEqual(self.send(43, fields(214606) + f(5, 1186) + f(5, 1189)), begin)
        self.send(45, report(begin, status=2))
        self.assertFalse(self.stage(214606).get('is_done'))
        self.begin(10101, 501, expected=5)
        self.send(43, fields(10101) + f(5, 1189), 5)

    def test_owned_kallen_no_experience_and_no_team_overwrite(self):
        presets_gm.apply_full_preset(self.save)
        state = self.save.reload()
        state['stages'].append(dict(id=214828, progress=1))
        next(a for a in state['avatars'] if a['id'] == 112).update(level=10, exp=0)
        self.save.commit()
        before = deepcopy(state)
        for sid in range(214901, 214907):
            self.send(45, report(self.begin(sid, 112, 0, 0), f(4, 25)))
            state = self.restart()
            self.assertEqual(next(a for a in state['avatars'] if a['id'] == 112)['exp'], 0)
            self.assertEqual(state['teams'], before['teams'])
            self.assertEqual(state.get('extra_story_challenge_runtime'), before.get('extra_story_challenge_runtime'))
        self.assertEqual(self.query(602, fields(110))[2], [1])
        self.assertIn(214911, self.stage_list())

    def test_invalid_legacy_team_or_retracted_gate_can_only_abandon(self):
        for wrong_team in (True, False):
            begin = self.begin(214601, 501)
            old = json.loads(self.path.read_bytes())
            if wrong_team:
                old['stage_runtime']['active'].update(avatar_ids=[101], trial_ids=[])
            else:
                next(r for r in old['stages'] if r['id'] == 10101)['progress'] = 0
            self.path.write_text(json.dumps(old), encoding='utf8')
            self.restart()
            before = self.path.read_bytes()
            self.send(45, report(begin), 2)
            self.assertEqual(self.path.read_bytes(), before)
            self.send(45, report(begin, status=4))
            state = self.restart()
            self.assertIsNone(state['stage_runtime']['active'])
            self.assertFalse(self.stage(214601).get('is_done'))
            self.assertEqual(state['main'], old['main'])
            self.assertEqual(state['avatars'], old['avatars'])

    def test_first_clear_changed_during_trial_cannot_reissue_drops(self):
        start = self.begin(214601, 501)
        self.assertTrue(self.save.data['stage_runtime']['active']['first_clear'])
        self.save.data['stages'].append(dict(id=214601, progress=1))
        self.save.commit()
        before = self.path.read_bytes()
        self.send(45, report(start), 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.send(45, report(start, status=4))
        self.assertTrue(self.stage(214601)['is_done'])
        self.assertFalse(any(a['id'] == 501 for a in self.save.data['avatars']))

    def test_all_six_initial_challenges_partial_story_levels_snapshots_and_reset(self):
        seed = self.path.read_bytes()
        for line in self.lines:
            lid, cid = line['lineId'], line['challengeChapterId']
            story = [r for r in self.rows if r['lineId'] == lid and not r['isChallenge']]
            first = next(r['levelId'] for r in self.rows if r['chapterId'] == cid)
            with self.subTest(line=lid):
                self.path.write_bytes(seed)
                state = self.restart()
                state['local_snapshots']['extra_story_challenge_modes'] = {str(cid): dict(choose_difficulty=0)}
                # Even the last story stage alone must not auto-select a difficulty.
                state['stages'].extend(dict(id=r['levelId'], progress=1) for r in story[1:])
                self.save.commit()
                self.assertNotIn(first, self.stage_list())
                self.assertEqual(self.query(602, fields(cid))[2], [0])
                self.begin(first, expected=2)
                self.send(936, fields(lid), 2)
                state = self.save.reload()
                state['stages'].append(dict(id=story[0]['levelId'], progress=1))
                state['main']['level'] = line['challengeMinLv'] - 1
                self.save.commit()
                self.assertNotIn(first, self.stage_list())
                self.send(604, fields(cid, 1), 6)
                state = self.save.reload()
                state['main']['level'] += 1
                self.save.commit()
                state = self.restart()
                before = self.path.read_bytes()
                rows = self.stage_list()
                self.assertEqual(rows[first], {1: [first], 2: [0]})
                self.assertTrue(all(rows[r['levelId']][16] == [1] for r in story))
                self.assertEqual(self.query(602, fields(cid)), {1: [0], 2: [1], 3: [0], 5: [cid]})
                desc = extra_story.gm_describe_extra_story(state)
                self.assertEqual(next(x for x in desc['lines'] if x['id'] == lid)['challenge_difficulty'], 1)
                self.assertEqual(before, self.path.read_bytes())
                self.send(45, report(self.begin(first), status=2))
                self.assertFalse(self.stage(first).get('is_done'))
                self.send(45, report(self.begin(first)))
                self.assertTrue(self.stage(first)['is_done'])
                self.assertEqual(self.query(602, fields(cid))[3], [1])
                self.send(604, fields(cid, 0))
                self.assertFalse(extra_story.bound_equipment_ids(self.restart()))
                self.assertEqual(self.save.data['extra_story_challenge_runtime'][str(cid)]['choose_difficulty'], 0)
                self.assertEqual(self.query(602, fields(cid))[2], [1])
                self.send(604, fields(cid, 1))
                self.assertEqual(self.stage_list()[first][16], [1])

    def test_reaching_level_after_story_refreshes_chapter_stage_and_mode(self):
        seed = self.path.read_bytes()
        for line, first in zip(self.lines[:2], (214701, 214721)):
            cid = line['challengeChapterId']
            self.path.write_bytes(seed)
            state = self.restart()
            level = line['challengeMinLv'] - 1
            state['main'].update(level=level, exp=resource_recovery.PLAYER_LEVELS[level]['exp'] - 1)
            state['stages'].extend(dict(id=r['levelId'], progress=1) for r in self.rows
                                   if r['lineId'] == line['lineId'] and not r['isChallenge'])
            state['local_snapshots']['extra_story_chapters'] = [{'chapter_id': line['storyChapterId']}]
            self.save.commit()
            self.assertNotIn(first, self.stage_list())
            with live_client(self.path.parent, self.path) as client:
                client.sendall(frame29.pack(43, fields(10101, 101)))
                entry = c.decode(bytes.fromhex(recv_packet(client)['body_hex']))
                client.sendall(frame29.pack(45, report(entry)))
                batch = [recv_packet(client) for _ in range(8)]
            self.assertEqual([p['header']['cmd'] for p in batch], [46, 11, 25, 27, 42, 557, 232, 603])
            snapshots = {p['header']['cmd']: c.decode(bytes.fromhex(p['body_hex'])) for p in batch}
            self.assertIn(first, [c.decode(r)[1][0] for r in snapshots[42][2]])
            self.assertIn(cid, [c.decode(r)[1][0] for r in snapshots[232][2]])
            self.assertEqual(snapshots[603], {1: [0], 2: [1], 3: [0], 5: [cid]})
            self.assertEqual(self.restart()['main']['level'], level + 1)
            self.assertEqual(self.query(602, fields(cid)), snapshots[603])

    def test_old_flags_no_reward_replay_and_cross_line(self):
        state = self.save.data
        self.send(604, fields(108, 1))
        state = self.save.reload()
        state['stages'].extend([dict(id=214821, progress=1, challenge_index_list=[0, 2]),
                                dict(id=214828, progress=1, is_done=False),
                                dict(id=214901, progress=0, is_done=True),
                                dict(id=214902, progress=0), dict(id=101601, progress=1)])
        self.path.write_text(json.dumps(state), encoding='utf8')
        original = self.path.read_bytes()
        state = self.restart()
        view = self.stage_list()
        self.assertEqual([view[i][16] for i in (214821, 214828, 214901)], [[1], [1], [0]])
        self.assertIn(214822, view)
        self.assertNotIn(214902, view)
        self.assertNotIn(16, view[101601])
        self.assertEqual(self.path.read_bytes(), original)
        self.save.commit()
        repaired = self.restart()
        self.assertEqual(self.stage(214821)['challenge_index_list'], [0, 2])
        self.assertEqual(repaired['main'], state['main'])
        self.assertFalse(repaired.get('stage_runtime', {}).get('settlements'))
        self.send(45, report(self.begin(214901, 112), status=2))
        self.assertNotIn(214902, self.stage_list())
        self.send(45, report(self.begin(214901, 112)))
        self.assertIn(214902, self.stage_list())
        self.send(45, report(self.begin(214901, 112), status=2))
        self.assertEqual(self.stage_list()[214901][16], [1])


class Newbie135(CampaignCase):
    def test_live_presets_both_routes_and_level_refresh(self):
        self.ctx.gm_assets = tuple(json.loads((ASSETS / name).read_bytes())
                                   for name in ('prototype-data.json', 'story-data.json'))
        self.catalog['gm_prototype'] = self.ctx.gm_assets[0]
        batches = []

        def capture(packets):
            batches.append({code: c.decode(body) for code, body, rc in packets if not rc})
            return 1

        with patch.object(self.ctx, 'has_live_sessions', return_value=True), patch.object(
                self.ctx, 'push_live', side_effect=capture):
            for route in ('legacy', 'ui'):
                for preset, days in (('reset', 1), ('full', 0)):
                    if route == 'legacy':
                        gm.legacy(self.ctx, '/gm/preset/' + preset, {})
                    else:
                        gm.command(self.ctx, dict(action='preset', kind=preset))
                    batch = batches.pop()
                    self.assertEqual(batch[335], {1: [0], 2: [days]})
                    self.assertLess(list(batch).index(335), list(batch).index(128))
                    self.assertEqual(self.send(334), batch[335])
                    self.assertEqual(self.query(125), batch[126])
                    self.assertEqual(self.send(121), batch[122])
                    if days:
                        self.send(336, fields(1))
                        gm.command(self.ctx, dict(action='captain', values={'level': 20}))
                        captain = batches.pop()
                        self.assertEqual(captain[335], {1: [0], 2: [1], 3: [1]})
                        self.assertEqual(self.query(125), captain[126])
                    else:
                        before = self.path.read_bytes()
                        self.send(336, fields(1), 1)
                        self.assertEqual(self.path.read_bytes(), before)
        self.assertFalse(batches)

    def test_stale_claim_gets_current_day_over_loopback(self):
        presets_gm.apply_full_preset(self.save)
        with live_client(self.path.parent, self.path) as client:
            before = self.path.read_bytes()
            for _ in range(2):
                client.sendall(frame29.pack(336, fields(1)))
                packets = [recv_packet(client), recv_packet(client)]
                self.assertEqual([r['header']['cmd'] for r in packets], [337, 335])
                self.assertEqual(c.decode(bytes.fromhex(packets[0]['body_hex']))[1], [1])
                self.assertEqual(c.decode(bytes.fromhex(packets[1]['body_hex'])), {1: [0], 2: [0]})
            self.assertEqual(self.path.read_bytes(), before)

    def test_refresh_only_does_not_write_or_claim_pending_rewards(self):
        presets_gm.reset_account(self.save)
        state = self.save.reload()
        state['main']['equipment_size_limit'] = 2
        self.save.commit()
        self.send(336, fields(1))
        state = self.save.reload()
        self.assertIn('signin_pending', state)
        state['main']['equipment_size_limit'] = 4
        state['newbie_runtime']['last_login_date'] = '2020-01-01'
        self.save.commit()
        before = deepcopy(state)
        original = self.path.read_bytes()
        for _ in range(2):
            self.assertEqual(c.decode(newbie.snapshot(state, c)[1])[3], [1])
        self.assertEqual(state, before)
        self.assertEqual(self.path.read_bytes(), original)
        self.send(334)
        self.assertNotIn('signin_pending', self.restart())
